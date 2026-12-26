#!/usr/bin/env python3
"""Reference labels, given by the operator in their own terminal: data/headers.jsonl ->
data/labels.jsonl.

    python3 label.py            label (about 50 questions; stop with q, run again to continue)
    python3 label.py --counts   the counts only: no header value is printed

It shows private header values, so it refuses to run inside an agent session or without a terminal.
Standard library only, and it does not import the rules it helps to judge.

About 200 mails of the last month are drawn. A mail is settled by rule when there is no doubt: the
operator replied to it and nothing says automatic -> personal; two independent families of headers
say automatic -> automatic. The others are asked, with a few settled-looking ones mixed in,
unmarked, to audit that rule.
"""

from __future__ import annotations

import argparse
import email.header
import json
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA, LABELS = HERE / "data/headers.jsonl", HERE / "data/labels.jsonl"
SEED = 20261226
TOTAL = 200
# Questions by stratum. `replied` has priority: every replied mail with a sign of automation is
# asked.
ASK = {"replied": 8, "one_family": 16, "weak": 16, "none": 11, "audit": 5}
ROBOT = re.compile(
    r"no[-_.]?reply|do[-_.]?not[-_.]?reply|notif|mailer-daemon|postmaster|bounce|newsletter", re.I
)
WEAK = re.compile(
    r"^(feedback-id|list-unsubscribe|x-auto-response-suppress|x-campaign.*|x-mailin-campaign|x-sg-eid|"
    r"x-mailgun-sid|x-mc-user|x-csa-complaints)$"
)
SHOWN = ("from", "reply-to", "to", "cc", "subject", "date")
KEYS = {"p": "personal", "a": "automatic", "g": "agentic", "s": "spam", "u": "unsure"}
# No person wrote it to its reader. The labels of 2026-12-26 say "automatic" for all three.
NOT_PERSONAL = frozenset({"automatic", "agentic", "spam"})


def families(row: dict) -> set[str]:
    """The independent kinds of evidence of automation in the headers of a mail."""
    out = set()
    for k, v in row["headers"]:
        k, v = k.lower(), " ".join(v.split()).lower()
        if k == "auto-submitted" and v != "no" or k in ("x-autoreply", "x-autorespond"):
            out.add("auto")
        elif (
            k in ("list-id", "list-post")
            or k == "precedence"
            and v.startswith(("bulk", "list", "junk"))
        ):
            out.add("list")
        elif k == "return-path" and v == "<>" or k == "x-failed-recipients":
            out.add("bounce")
        elif k == "from" and ROBOT.search(v.rpartition("<")[2]):
            out.add("robot")
        elif (
            k == "content-type" and "text/calendar" in v or k == "content-class" and "calendar" in v
        ):
            out.add("calendar")
        elif WEAK.match(k):
            out.add("weak")
    return out


def stratum(row: dict) -> str:
    f = families(row)
    if row["replied"]:
        return "replied" if f else "settled_personal"
    if len(f) >= 2:
        return "settled_automatic"
    return "none" if not f else "weak" if f == {"weak"} else "one_family"


def draw(rows: list[dict]) -> tuple[list[dict], dict[str, str], dict[str, int]]:
    """The mails to ask about, the labels settled by rule, and the size of each stratum."""
    rng = random.Random(SEED)
    by: dict[str, list[dict]] = {}
    for r in rows:
        if r["set"] == "period":
            by.setdefault(stratum(r), []).append(r)
    sizes = {k: len(v) for k, v in by.items()}
    for v in by.values():
        rng.shuffle(v)
    ask = [r for s in ("replied", "one_family", "weak", "none") for r in by.get(s, [])[: ASK[s]]]
    auto = by.get("settled_automatic", [])
    ask += auto[: ASK["audit"]]
    personal = by.get("settled_personal", [])
    settled = {r["id"]: "personal" for r in personal}
    left = TOTAL - len(ask) - len(settled)
    settled |= {r["id"]: "automatic" for r in auto[ASK["audit"] :][: max(left, 0)]}
    rng.shuffle(ask)
    return ask, settled, sizes


def decode(value: str) -> str:
    try:
        value = str(email.header.make_header(email.header.decode_header(value)))
    except (LookupError, ValueError, email.header.HeaderParseError):
        pass
    # Mail is untrusted: no control character reaches the terminal.
    return "".join(c for c in " ".join(value.split()) if c.isprintable())[:300]


def load_labels() -> dict[str, dict]:
    return {r["id"]: r for r in map(json.loads, LABELS.open())} if LABELS.exists() else {}


def save(row_id: str, label: str, by: str, stratum_: str) -> None:
    fd = os.open(LABELS, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps({"id": row_id, "label": label, "by": by, "stratum": stratum_}) + "\n")


def counts(
    ask: list[dict], settled: dict[str, str], sizes: dict[str, int], done: dict[str, dict]
) -> dict:
    return {
        "strata": sizes,
        "to_ask": len(ask),
        "asked_so_far": sum(r["id"] in done for r in ask),
        "settled_by_rule": dict(Counter(settled.values())),
        "labels": {
            f"{s} {by} {lab}": n
            for (s, by, lab), n in sorted(
                Counter((d["stratum"], d["by"], d["label"]) for d in done.values()).items()
            )
        },
    }


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    p.add_argument("--counts", action="store_true", help="print counts only, no header value")
    a = p.parse_args()
    rows = [json.loads(line) for line in DATA.open()]
    ask, settled, sizes = draw(rows)
    done = load_labels()
    if a.counts:
        print(json.dumps(counts(ask, settled, sizes, done)))
        return 0
    if os.environ.get("CLAUDECODE") or os.environ.get("CODEX_SANDBOX"):
        print(
            "label.py: shows private mail headers: run it in your own terminal, not in an agent",
            file=sys.stderr,
        )
        return 2
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("label.py: needs a terminal", file=sys.stderr)
        return 2
    strata = {r["id"]: stratum(r) for r in rows}
    for i, lab in settled.items():
        if i not in done:
            save(i, lab, "rule", strata[i])
    todo = [r for r in ask if r["id"] not in done]
    print(
        "personal: a person wrote this to you, or to a few people with you (also through a tool).\n"
        "automatic: notification, newsletter, mass mail, mailing list, invitation, auto-reply.\n"
        "agentic: an AI agent wrote and sent it.\n"
        "spam: unsolicited mail, whoever or whatever wrote it.\n"
    )
    for n, r in enumerate(todo, len(ask) - len(todo) + 1):
        h: dict[str, str] = {}
        for k, v in r["headers"]:
            h.setdefault(k.lower(), decode(v))
        print(f"\033[1m[{n}/{len(ask)}]\033[0m")
        for k in SHOWN:
            if h.get(k):
                print(f"  {k + ':':<10}{h[k]}")
        while (
            c := input("  [p]ersonal [a]utomatic a[g]entic [s]pam [u]nsure [q]uit > ")
            .strip()
            .lower()
        ) not in (
            *KEYS,
            "q",
        ):
            pass
        if c == "q":
            print("Saved. Run it again to continue.")
            return 0
        save(r["id"], KEYS[c], "operator", strata[r["id"]])
        print()
    print("Done, thank you.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nSaved. Run it again to continue.")
        raise SystemExit(0) from None
