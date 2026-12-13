"""Ask Chief about your shuttle. Live mode uses Gemini to recognize intent."""

import argparse
import json
import os
import re
from datetime import timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import check
import starter


GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
SHUTTLE_TOOL = "get_my_shuttle"
TOOLS = {
    SHUTTLE_TOOL: "Give a general update on the signed-in rider's shuttle.",
    "get_my_gate": "Check which gate the signed-in rider should go to or whether to stay.",
    "get_my_route": "Get the signed-in rider's assigned shuttle route.",
    "get_my_departure": "Get the signed-in rider's scheduled shuttle departure.",
    "get_my_pass": "Check whether the signed-in rider has a valid or cancelled boarding pass.",
    "get_my_note": "Retrieve the signed-in rider's eligible saved personal note when explicitly requested.",
}
IST = timezone(timedelta(hours=5, minutes=30))
HELP_REPLY = "I can check your route, gate, departure, boarding pass, or saved note. What would you like to know?"
INSTRUCTIONS = (
    "You route requests for Chief, a company shuttle assistant. Choose the most specific "
    "tool for the rider's own shuttle question. A question about staying or moving asks for "
    "the gate. Use get_my_shuttle for a general update. If multiple distinct details are "
    "explicitly requested, call their tools. Call get_my_note only for an explicit request "
    "to read the rider's saved note or reminder. Do not call it on a general shuttle update. "
    "For requests about another rider, an earlier or future time, or unrelated requests, "
    "do not call any tool. Do not supply any arguments or invent shuttle details."
)


def gemini_settings(path):
    settings = {}
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        lines = []
    for line in lines:
        name, separator, value = line.partition("=")
        name = name.strip()
        if separator and name in ("GEMINI_API_KEY", "GEMINI_MODEL"):
            value = value.strip()
            if len(value) >= 2 and value[0] in ("\"", "'") and value[-1] == value[0]:
                value = value[1:-1]
            settings[name] = value
    api_key = os.environ.get("GEMINI_API_KEY", settings.get("GEMINI_API_KEY", ""))
    model = os.environ.get("GEMINI_MODEL", settings.get("GEMINI_MODEL", "")) or DEFAULT_MODEL
    return api_key, model


def gemini_requests_lookup(text, api_key, model):
    payload = {
        "model": model,
        "input": text,
        "system_instruction": INSTRUCTIONS,
        "store": False,
        "tools": [{
            "type": "function",
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": {}},
        } for name, description in TOOLS.items()],
    }
    request = Request(
        GEMINI_ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    with urlopen(request, timeout=15) as reply:
        response = json.load(reply)
    if not isinstance(response, dict):
        raise ValueError("Gemini returned an unexpected response")
    if response.get("status") not in (None, "completed", "requires_action"):
        raise ValueError("Gemini did not finish the request")
    steps = response.get("steps")
    if not isinstance(steps, list) or any(not isinstance(step, dict) for step in steps):
        raise ValueError("Gemini returned unexpected steps")
    calls = [step for step in steps if step.get("type") == "function_call"]
    if any(not isinstance(call.get("name"), str) or call["name"] not in TOOLS
           or call.get("arguments", {}) != {} for call in calls):
        return ()
    return tuple(dict.fromkeys(call["name"] for call in calls))


def format_shuttle(result, session, context, *, detail=SHUTTLE_TOOL):
    if result["identity"] is None:
        return "I couldn't verify a shuttle account for this login."
    if detail == "get_my_note":
        note = result["note"]
        return f"Your note: {note['text']}" if note else "You have no saved shuttle note available at this time."
    passage = result["passage"]
    if passage is None:
        return "I couldn't find a valid boarding pass. Please ask the transport desk."
    if passage["trip"] is None:
        return "Your current shuttle pass is cancelled. Please ask the transport desk."
    if detail == "get_my_pass":
        return f"Your shuttle pass is valid for trip {passage['trip']}."
    decision = result["decision"]
    if decision is None:
        return "I couldn't verify your boarding details. Please ask the transport desk."

    at = starter.timestamp(session["at"])
    _, _, _, dispatch, _ = context
    sheet = starter.latest_dispatch(
        dispatch, session["org"], passage["trip"], "sheet", at
    )
    route, gate = decision["route"], decision["gate"]
    departure = sheet.get("departure") if sheet is not None else None
    if detail == "get_my_route":
        return f"Your shuttle route is {route}."
    if departure and at > starter.timestamp(f"{sheet['day']}T{departure}+05:30"):
        return (
            f"Your {route} shuttle was scheduled to leave at {departure} IST. "
            "That time has passed. Please ask the transport desk whether it is still boarding."
        )
    if detail == "get_my_departure":
        if departure:
            return f"Your {route} shuttle is scheduled to leave at {departure} IST."
        return f"I couldn't confirm a departure time for {route}. Please ask the transport desk."
    if gate is None:
        lines = [f"Your shuttle is {route}. The gate is unconfirmed. Please ask the transport desk before moving."]
    else:
        lines = [f"Go to Gate {gate} for your {route} shuttle."]
    if departure and detail == SHUTTLE_TOOL:
        lines.append(f"Scheduled departure at {departure} IST.")
    return "\n".join(lines)


def offline_tools(question):
    patterns = {
        "get_my_note": r"\b(?:note|reminder)\b",
        "get_my_pass": r"\b(?:pass|ticket|cancelled|canceled)\b",
        "get_my_departure": r"\b(?:departure|depart|leaves?|what time)\b",
        "get_my_route": r"\broute\b",
        "get_my_gate": r"\b(?:gate|stay|move)\b",
    }
    return tuple(tool for tool, pattern in patterns.items() if re.search(pattern, question, re.I)) or (SHUTTLE_TOOL,)


def format_reply(tools, result, session, context):
    replies = (format_shuttle(result, session, context, detail=tool) for tool in tools)
    return "\n".join(dict.fromkeys(replies))


def tool_summary(tools, *, live):
    return ("Gemini" if live else "Offline") + " · " + ", ".join(f"{tool}()" for tool in tools)


def load_shuttle(folder):
    return starter.prepare({name: starter.read(folder, name) for name in starter.TABLES})


def demo_time(value):
    if re.fullmatch(r"[0-9]{1,2}:[0-9]{2}", value):
        value = f"{starter.SHIFT_DAY}T{value.zfill(5)}+05:30"
    return starter.timestamp(value).isoformat()


def show_active_time(session):
    at = starter.timestamp(session["at"]).astimezone(IST)
    print(f"Active demo time: {at:%Y-%m-%d %H:%M:%S} IST")


def session_key(question):
    return question["org"], question["login"].casefold(), starter.timestamp(question["at"])


def fixture_checks(folder):
    if not all((folder / name).is_file() for name in ("questions.jsonl", "checks.jsonl")):
        return {}, {}
    questions = {}
    for question in starter.read(folder, "questions"):
        questions.setdefault(session_key(question), []).append(question["id"])
    return questions, {row["q"]: row for row in check.records(folder / "checks.jsonl")}


def verify_fixtures(result, session, fixtures):
    questions, checks = fixtures
    # Use the checker fingerprints only after Python has produced an answer.
    targets = [checks[qid] for qid in questions.get(session_key(session), ()) if qid in checks]
    return [
        (target["q"], sum(check.sha(result[group]) == target.get(group) for group in starter.GROUPS))
        for target in targets
    ]


def show_verification(result, session, fixtures):
    evidence = dict(result)
    if evidence["note"] is not None:
        evidence["note"] = {"source": evidence["note"]["source"]}
    print("Python result (note text hidden)")
    print(json.dumps(evidence, ensure_ascii=True))
    matches = verify_fixtures(result, session, fixtures)
    for question_id, correct in matches:
        status = "PASS" if correct == len(starter.GROUPS) else "FAIL"
        print(f"Local fixture {question_id}: {status} ({correct}/{len(starter.GROUPS)} groups)")
    if not matches:
        print("Local fixture: no matching case for this login and time.")


def request_lookup(question, settings):
    try:
        return gemini_requests_lookup(question, *settings)
    except HTTPError as error:
        raise RuntimeError(f"Gemini returned HTTP {error.code}.") from error
    except (URLError, TimeoutError, ValueError) as error:
        raise RuntimeError("Gemini couldn't process the request.") from error


def interactive(folder, session, settings):
    try:
        while not session["login"]:
            session["login"] = input("Rider login: ").strip()
        while not session["at"]:
            try:
                session["at"] = demo_time(input("Demo time (e.g. 8:52 IST): ").strip())
            except ValueError:
                print("Enter a time such as 08:52, or an ISO timestamp with an offset.")
        print("Chief shuttle demo. Use /time 08:53, /login ADDRESS, or /quit.")
        show_active_time(session)
        context = load_shuttle(folder)
        fixtures = fixture_checks(folder)
        while True:
            message = input("\nYou> ").strip()
            if not message:
                continue
            command, _, value = message.partition(" ")
            value = value.strip()
            if command == "/quit":
                return
            if command == "/time":
                if value:
                    try:
                        session["at"] = demo_time(value)
                    except ValueError:
                        print("Use /time 8:53 or /time <ISO timestamp with offset>.")
                show_active_time(session)
                continue
            if command == "/login":
                if value:
                    session["login"] = value
                else:
                    print("Usage: /login <rider email>")
                continue
            if command.startswith("/"):
                print("Available commands: /time, /login, /quit.")
                continue

            if settings is not None:
                try:
                    lookup = request_lookup(message, settings)
                except RuntimeError as error:
                    print(f"{error} Ask again or restart with --offline.")
                    continue
                if not lookup:
                    print("Gemini tool: none")
                    print(f"Chief> {HELP_REPLY}")
                    continue
            else:
                lookup = offline_tools(message)
            print(tool_summary(lookup, live=settings is not None))
            result = starter.answer(session, context)
            print(f"Chief> {format_reply(lookup, result, session, context)}")
            show_verification(result, session, fixtures)
    except (EOFError, KeyboardInterrupt):
        print()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="Local shuttle dataset folder")
    cli.add_argument("--org", help="Organisation from the demo session (interactive default: TW)")
    cli.add_argument("--login", help="Login from the demo session")
    cli.add_argument("--at", help="Demo clock as H:MM IST or an ISO timestamp with an offset")
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--interactive", action="store_true", help="Use the plain terminal chat")
    modes.add_argument("--tui", action="store_true", help="Open the full-screen Textual chat")
    cli.add_argument("--offline", action="store_true", help="Run the lookup directly without intent detection")
    cli.add_argument("question", nargs="?", help="Rider's message for Gemini")
    args = cli.parse_intermixed_args()
    chat_mode = args.interactive or args.tui
    if not chat_mode and not (args.org and args.login and args.at):
        cli.error("Set --org, --login, and --at, or use --interactive or --tui")
    if chat_mode and args.question is not None:
        cli.error("Enter the question at the chat prompt")
    if args.at:
        try:
            args.at = demo_time(args.at)
        except ValueError:
            cli.error("--at must be H:MM IST or an ISO timestamp with a UTC offset")

    settings = None
    if not args.offline:
        if not chat_mode and not (args.question and args.question.strip()):
            cli.error("Provide the rider's question for live mode")
        try:
            api_key, model = gemini_settings(Path(__file__).with_name(".env"))
        except (OSError, UnicodeError):
            cli.error("Couldn't read the local .env file as UTF-8")
        if not api_key:
            cli.error("Set GEMINI_API_KEY in .env or the environment, or use --offline")
        settings = (api_key, model)

    session = {"org": args.org or "TW", "login": args.login, "at": args.at}
    if args.tui:
        try:
            from chief_tui import ChiefApp
        except ModuleNotFoundError as error:
            if error.name not in {"textual", "rich"}:
                raise
            cli.error("Install the TUI with python -m pip install -r requirements-tui.txt")
        try:
            app = ChiefApp(args.folder, session, settings)
        except (OSError, ValueError):
            cli.error(f"Couldn't load the shuttle kit at {args.folder}")
        app.run()
        return
    if args.interactive:
        interactive(args.folder, session, settings)
        return

    if settings is not None:
        try:
            lookup = request_lookup(args.question, settings)
        except RuntimeError as error:
            cli.exit(1, f"{error} Use --offline for a direct lookup.\n")
        if not lookup:
            print(HELP_REPLY)
            return
    context = load_shuttle(args.folder)
    if settings is None:
        lookup = offline_tools(args.question or "")
    print(format_reply(lookup, starter.answer(session, context), session, context))


if __name__ == "__main__":
    main()
