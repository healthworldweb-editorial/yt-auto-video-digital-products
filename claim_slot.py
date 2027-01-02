#!/usr/bin/env python3
"""Claim the current UTC publish slot so one slot can never publish twice.

The slot is the latest of 04:00, 10:00, 16:00 UTC that is not in the future, so a
cron fire at 16:17 and a delayed fire at 21:40 both resolve to the same slot.
The claim lives in content/slots.json and is committed before any topic is
chosen; whoever commits first owns the slot and every later run for it exits.
"""
import datetime as dt
import json
import os
import pathlib
import re
import sys

SLOT_HOURS = (4, 10, 16)
ROOT = pathlib.Path(__file__).resolve().parent
LEDGER = ROOT / "content" / "slots.json"


def current_slot(now):
    hours = [h for h in SLOT_HOURS if h <= now.hour]
    if not hours:
        return None
    return "%s-%02d" % (now.strftime("%Y-%m-%d"), max(hours))


def intended_slot(raw):
    """The slot the dispatcher meant to fill, passed as a workflow input.

    The clock is only right while an event arrives close to its own schedule mark.
    A delayed event would otherwise claim the next slot and leave its own empty,
    so the dispatcher names the slot and this trusts it after checking the shape.
    """
    raw = (raw or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})-(\d{2})$", raw)
    if not m or int(m.group(4)) not in SLOT_HOURS:
        return None
    return raw


def main():
    now = dt.datetime.now(dt.timezone.utc)
    named = intended_slot(os.environ.get("INTENDED_SLOT", ""))
    slot = named or current_slot(now)
    if slot is None:
        print("before the first slot of the day; nothing to claim")
        return 1
    print("slot %s (%s)" % (slot, "named by the dispatcher" if named else "from the clock"))
    data = {}
    if LEDGER.exists():
        try:
            data = json.loads(LEDGER.read_text())
        except ValueError:
            print("::error::content/slots.json is not valid JSON; refusing to claim")
            return 1
    slots = data.setdefault("slots", {})
    if slot in slots:
        row = slots.get(slot) or {}
        print("slot %s already claimed by run %s (video %s); nothing to do"
              % (slot, row.get("run") or "?", row.get("video") or "pending"))
        return 1
    slots[slot] = {
        "claimed_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run": os.environ.get("GITHUB_RUN_ID", ""),
        "event": os.environ.get("GITHUB_EVENT_NAME", ""),
        "video": None,
    }
    data.setdefault("schema", 1)
    data.setdefault("channel", "digital-products")
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    print(slot)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

