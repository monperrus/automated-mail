"""Command line: print the verdict on a mail file and the headers that decided."""

from __future__ import annotations

import argparse
import email
import email.policy
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict

from ._rules import classify


def main(argv: Sequence[str] | None = None) -> int:
    """Exit 0 after a verdict, 2 when the file cannot be read."""
    p = argparse.ArgumentParser(
        prog="automated-mail",
        description="Is this mail automatic? Reads its headers only.",
        epilog="Exit: 0 a verdict was printed, 2 the file cannot be read.",
    )
    p.add_argument("file", help="a mail file (.eml), - for the standard input")
    p.add_argument("--json", action="store_true", help="print the verdict as one JSON object")
    p.add_argument(
        "--person-domain",
        action="append",
        default=[],
        metavar="DOMAIN",
        help="ignore list and campaign headers for this sender domain (repeatable)",
    )
    a = p.parse_args(argv)
    try:
        if a.file == "-":
            raw = sys.stdin.buffer.read()
        else:
            with open(a.file, "rb") as f:
                raw = f.read()
    except OSError as e:
        print(f"automated-mail: {a.file}: {e.strerror}", file=sys.stderr)
        return 2
    msg = email.message_from_bytes(raw, policy=email.policy.compat32)
    v = classify(msg, person_domains=frozenset(d.lower() for d in a.person_domain))
    if a.json:
        print(json.dumps(asdict(v), ensure_ascii=False))
        return 0
    label = (
        "automatic" if v.automatic else "sent through a service" if v.signals else "not automatic"
    )
    print(f"{label} ({v.reason})" if v.reason else label)
    for s in v.signals:
        print(f"  {s.strength} {s.kind}  {s.header}: {s.value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
