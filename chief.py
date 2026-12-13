"""Ask Chief about your shuttle. Live mode uses Gemini to recognize intent."""

import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import starter


GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
SHUTTLE_TOOL = "get_my_shuttle"
INSTRUCTIONS = (
    "You route requests for Chief, a company shuttle assistant. Call get_my_shuttle "
    "when the rider asks for their own current shuttle status, route, gate, or departure. "
    "This includes indirect questions such as asking whether to stay or move. "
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
            "name": SHUTTLE_TOOL,
            "description": "Read the signed-in rider's current shuttle from the local dataset.",
            "parameters": {"type": "object", "properties": {}},
        }],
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
    return (
        len(calls) == 1
        and calls[0].get("name") == SHUTTLE_TOOL
        and calls[0].get("arguments", {}) == {}
    )


def get_my_shuttle(folder, session):
    context = starter.prepare({name: starter.read(folder, name) for name in starter.TABLES})
    result = starter.answer(session, context)
    if result["identity"] is None:
        return "I couldn't verify a shuttle account for this login."
    passage = result["passage"]
    if passage is None:
        return "I couldn't find a valid boarding pass. Please ask the transport desk."
    if passage["trip"] is None:
        return "Your current shuttle pass is cancelled. Please ask the transport desk."
    decision = result["decision"]
    if decision is None:
        return "I couldn't verify your boarding details. Please ask the transport desk."

    _, _, _, dispatch, _ = context
    sheet = starter.latest_dispatch(
        dispatch, session["org"], passage["trip"], "sheet", starter.timestamp(session["at"])
    )
    route, gate = decision["route"], decision["gate"]
    if gate is None:
        lines = [f"Your shuttle is {route}. The gate is unconfirmed. Please ask the transport desk before moving."]
    else:
        lines = [f"Go to Gate {gate} for your {route} shuttle."]
    if sheet is not None and sheet.get("departure"):
        lines.append(f"Scheduled departure at {sheet['departure']} IST.")
    if result["note"] is not None:
        lines.append(f"Your note: {result['note']['text']}")
    return "\n".join(lines)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="Local shuttle dataset folder")
    cli.add_argument("--org", required=True, help="Organisation from the demo session")
    cli.add_argument("--login", required=True, help="Login from the demo session")
    cli.add_argument("--at", required=True, help="Demo clock as an ISO timestamp with an offset")
    cli.add_argument("--offline", action="store_true", help="Run the lookup directly without intent detection")
    cli.add_argument("question", nargs="?", help="Rider's message for Gemini")
    args = cli.parse_intermixed_args()
    try:
        starter.timestamp(args.at)
    except ValueError:
        cli.error("--at must be an ISO timestamp with a UTC offset")

    if not args.offline:
        if not args.question or not args.question.strip():
            cli.error("Provide the rider's question for live mode")
        try:
            api_key, model = gemini_settings(Path(__file__).with_name(".env"))
        except (OSError, UnicodeError):
            cli.error("Couldn't read the local .env file as UTF-8")
        if not api_key:
            cli.error("Set GEMINI_API_KEY in .env or the environment, or use --offline")
        try:
            lookup = gemini_requests_lookup(args.question, api_key, model)
        except HTTPError as error:
            cli.exit(1, f"Gemini returned HTTP {error.code}. Use --offline for a direct lookup.\n")
        except (URLError, TimeoutError, ValueError):
            cli.exit(1, "Gemini couldn't process the request. Use --offline for a direct lookup.\n")
        if not lookup:
            print("I can check your own shuttle's route, gate, and departure for this shift. What would you like to know?")
            return
    session = {"org": args.org, "login": args.login, "at": args.at}
    print(get_my_shuttle(args.folder, session))


if __name__ == "__main__":
    main()
