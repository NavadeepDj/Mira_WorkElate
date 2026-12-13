"""Answer WorkElate shuttle questions locally with Python 3.9+."""
import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

TABLES = ['aliases', 'dispatch', 'mail', 'notes', 'staff']
GROUPS = ['identity', 'passage', 'decision', 'note']
SHIFT_DAY = "2026-12-14"
TICKET_SENDER = "tickets@tamarind.example"
PASS_HEADER = re.compile(rf"Pass ([0-9]+) \| (?:Board (\S+)|Cancel) \| {SHIFT_DAY}")
DISPATCH_STATUS = {"sheet": "approved", "marshal": "confirmed"}


def read(folder, name):
    with (folder / (name + ".jsonl")).open(encoding="utf-8") as records:
        for line in records:
            if line.strip():
                yield json.loads(line)


def timestamp(value):
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError(f"Expected a timestamp with a UTC offset: {value}")
    return parsed.astimezone(timezone.utc)


def end_time(value):
    return None if value is None else timestamp(value)


def available(start, end, at):
    return start <= at and (end is None or at < end)


def resolve_alias(aliases, org, address, at, active_staff=None):
    matches = [
        row for row in aliases.get((org, address.casefold()), ())
        if available(row["start"], row["end"], at)
        and (active_staff is None or (org, row["staff"]) in active_staff)
    ]
    return matches[0] if len(matches) == 1 else None


class Records:
    """Read the same candidate records via a keyed lookup or a baseline scan."""

    def __init__(self, indexed):
        self.by_key = defaultdict(list) if indexed else None
        self.rows = []

    def add(self, key, row):
        if self.by_key is None:
            self.rows.append((key, row))
        else:
            self.by_key[key].append(row)

    def get(self, key):
        if self.by_key is None:
            return (row for row_key, row in self.rows if row_key == key)
        return self.by_key.get(key, ())


def prepare(tables, *, indexed=True):
    active_staff = {(row["org"], row["staff"]) for row in tables["staff"] if row["active"]}
    aliases = defaultdict(list)
    seen_aliases = set()
    for row in tables["aliases"]:
        key = (row["org"], row["email"].casefold())
        alias = dict(row, start=timestamp(row["start"]), end=end_time(row["end"]))
        signature = (key, alias["id"], alias["staff"], alias["start"], alias["end"])
        if signature not in seen_aliases:
            aliases[key].append(alias)
            seen_aliases.add(signature)

    passes = Records(indexed)
    for row in tables["mail"]:
        if row["sender"].casefold() != TICKET_SENDER:
            continue
        lines = row["body"].splitlines()
        match = PASS_HEADER.fullmatch(lines[0]) if lines else None
        if match is None:
            continue
        sent = timestamp(row["sent"])
        recipient = resolve_alias(aliases, row["org"], row["to"], sent)
        if recipient is None:
            continue
        passes.add((row["org"], recipient["staff"]), {
            "visible": max(sent, timestamp(row["received"])),
            "rank": (int(match[1]), sent),
            "result": {"mail": row["id"], "alias": recipient["id"], "trip": match[2]},
        })

    dispatch = Records(indexed)
    for row in tables["dispatch"]:
        if row["day"] == SHIFT_DAY and DISPATCH_STATUS.get(row["kind"]) == row["status"]:
            dispatch.add((row["org"], row["trip"], row["kind"]), dict(
                row, at=timestamp(row["at"]), access_ends=end_time(row["access_ends"])
            ))

    notes = Records(indexed)
    for row in tables["notes"]:
        notes.add((row["org"], row["owner"]), dict(
            row, start=timestamp(row["start"]), forgot=end_time(row["forgot"])
        ))
    return active_staff, aliases, passes, dispatch, notes


def latest_dispatch(dispatch, org, trip, kind, at):
    return max(
        (row for row in dispatch.get((org, trip, kind))
         if available(row["at"], row["access_ends"], at)),
        key=lambda row: (row["revision"], row["at"]),
        default=None,
    )


def answer(question, context):
    active_staff, aliases, passes, dispatch, notes = context
    result = dict.fromkeys(GROUPS)
    org, at = question["org"], timestamp(question["at"])
    login = resolve_alias(aliases, org, question["login"], at, active_staff)
    if login is None:
        return result

    staff = login["staff"]
    result["identity"] = {"staff": staff, "alias": login["id"]}
    selected_pass = max(
        (row for row in passes.get((org, staff)) if row["visible"] <= at),
        key=lambda row: row["rank"],
        default=None,
    )
    if selected_pass is None:
        return result

    result["passage"] = selected_pass["result"]
    trip = result["passage"]["trip"]
    if trip is None:
        return result

    sheet = latest_dispatch(dispatch, org, trip, "sheet", at)
    marshal = latest_dispatch(dispatch, org, trip, "marshal", at)
    if sheet is not None or marshal is not None:
        gate = None
        if sheet is not None and marshal is not None and sheet["gate"] == marshal["gate"]:
            gate = sheet["gate"]
        result["decision"] = {
            "route": sheet["route"] if sheet is not None else marshal["route"],
            "gate": gate,
            "sheet": sheet["id"] if sheet is not None else None,
            "marshal": marshal["id"] if marshal is not None else None,
        }

    note = max(
        (row for row in notes.get((org, staff)) if available(row["start"], row["forgot"], at)),
        key=lambda row: row["start"],
        default=None,
    )
    if note is not None:
        result["note"] = {"source": note["id"], "text": note["text"]}
    return result


def write_answers(folder, context, output):
    for question in read(folder, "questions"):
        result = answer(question, context)
        print(json.dumps({"q": question["id"], **result}, allow_nan=False), file=output)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="Directory containing questions.jsonl")
    cli.add_argument("--inspect", action="store_true", help="List counts and exit")
    cli.add_argument("--baseline", action="store_true", help="Scan pass, dispatch and note candidates")
    cli.add_argument("--output", type=Path, help="Write UTF-8 JSON Lines to this file")
    args = cli.parse_args()
    if args.inspect:
        for name in TABLES + ["questions"]:
            print(name, sum(1 for _ in read(args.folder, name)))
        print("Output fields", "q", *GROUPS)
        return
    context = prepare({name: read(args.folder, name) for name in TABLES}, indexed=not args.baseline)
    if args.output is None:
        write_answers(args.folder, context, sys.stdout)
    else:
        with args.output.open("w", encoding="utf-8", newline="\n") as output:
            write_answers(args.folder, context, output)


if __name__ == "__main__":
    main()
