#!/usr/bin/env python3
"""Private reference data: the headers of received mails -> data/headers.jsonl. No body is stored;
prints counts only.

Runs outside the sandbox (it reads the mail store). Row: id, set (period: 2026-11-26 to 2026-12-26
| 2022), replied (did the operator answer this mail), headers (a list of [name, value], in order;
repeated headers kept).
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import json
import os
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAILS = HERE.parent / "comparison-llm-detectors/data/emails/inbox/mails.jsonl"
SKIP = (
    "received",
    "arc-",
    "dkim-signature",
    "x-ms-exchange-",
    "x-microsoft-antispam",
    "authentication-results",
)


def headers(path: str) -> list[list[str]] | None:
    try:
        with open(path, "rb") as f:
            m = email.message_from_bytes(f.read(1 << 18), policy=email.policy.compat32)
    except OSError:
        return None
    return [[k, str(v)] for k, v in m.items() if not k.lower().startswith(SKIP)]


def main() -> None:
    rows = [r for r in map(json.loads, MAILS.open()) if r["status"] not in ("own", "unreadable")]
    ids = set(
        subprocess.run(
            ["notmuch", "search", "--exclude=false", "--output=messages", "tag:replied"],
            check=True,
            capture_output=True,
            text=True,
        )
        .stdout.replace("id:", "")
        .split()
    )
    with ProcessPoolExecutor(4) as ex:
        hs = list(ex.map(headers, [r["path"] for r in rows], chunksize=100))
    n: Counter[str] = Counter()
    with os.fdopen(
        os.open(HERE / "data/headers.jsonl", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w"
    ) as f:
        for r, h in zip(rows, hs, strict=True):
            if h is None:
                n["unreadable"] += 1
                continue
            mid = next((v for k, v in h if k.lower() == "message-id"), "").strip().strip("<>")
            n.update([r["set"], f"{r['set']} replied"] if mid in ids else [r["set"]])
            f.write(
                json.dumps(
                    {
                        "id": hashlib.sha256(r["path"].encode()).hexdigest()[:16],
                        "set": r["set"],
                        "replied": mid in ids,
                        "headers": h,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    print(json.dumps(n))


if __name__ == "__main__":
    main()
