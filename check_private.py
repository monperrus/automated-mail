#!/usr/bin/env python3
"""Proof that no private value is in the repository's history: exit 0 when none is.

Every header value of data/headers.jsonl, and every address and display name inside one, is searched
as whole words in every blob, path, commit message and author of every commit, whatever the case.
A hit is printed as a header name with the row id, never as a value.

Not a hit, since it identifies nobody: a value under 6 characters; one or two common words of the
dictionary (names are not common words); PUBLIC, the words of the mail standards and of this
repository's own authors.
"""

from __future__ import annotations

import email.utils
import json
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIN = 6
PUBLIC = frozenset(
    {
        "auto-generated",
        "auto-replied",
        "auto_reply",
        "text/calendar",
        "text/plain",
        "urn:content-classes:calendarmessage",
        "urn:content-classes:message",
        "mail delivery system",
        "mailer-daemon",
        "notifications",
        "noreply",
        "do not reply",
        "anthropic",
        "claude",
        "github",
        "python",
        "martin monperrus",
        "monperrus martin",
        "monperrus",
        "martin",
    }
)
ADDRESSED = re.compile(r"^(from|to|cc|bcc|sender|reply-to|return-path|delivered-to|x-original-to)$")


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(HERE), *args], check=True, capture_output=True).stdout


def history() -> str:
    """Everything a push of every branch would publish, as one lower-case text."""
    parts = [
        git("log", "--all", "--format=%an %ae %cn %ce%n%B"),
        git("log", "--all", "--name-only", "--format="),
    ]
    for line in git("rev-list", "--all", "--objects").splitlines():
        sha = line.split()[0].decode()
        if git("cat-file", "-t", sha).strip() == b"blob":
            parts.append(git("cat-file", "blob", sha))
    return " ".join(b"\n".join(parts).decode("utf-8", "replace").lower().split())


def values(name: str, raw: str) -> Iterator[str]:
    """What is searched for one header: its whole value, then the addresses and names in it."""
    whole = " ".join(raw.lower().split()).strip("'\" ")
    yield whole
    yield from re.findall(r"[^\s<>\"',;:()\[\]]+@[^\s<>\"',;:()\[\]]+", whole)
    if ADDRESSED.match(name):
        yield from (n for n, _ in email.utils.getaddresses([whole]))


def search(rows: list[dict[str, object]], text: str) -> list[str]:
    """`header row-id` of each private value that is in the text."""
    seen: dict[str, str] = {}
    for r in rows:
        for k, v in r["headers"]:  # type: ignore[attr-defined]
            for x in values(k.lower(), v):
                if len(x) >= MIN and x not in PUBLIC:
                    seen.setdefault(x, f"{k.lower()} {r['id']}")
    common = common_words()
    return sorted(where for x, where in seen.items() if x in text and identifies(x, text, common))


def common_words() -> frozenset[str]:
    """The dictionary without its capitalised entries, the names."""
    lines = Path("/usr/share/dict/words").read_text().splitlines()
    names = {w.lower() for w in lines if not w.islower()}
    return frozenset(w for w in lines if w.islower()) - names


def identifies(x: str, text: str, common: frozenset[str]) -> bool:
    """Is x in the text as whole words, and more than one or two common words?"""
    words = x.split()
    if len(words) <= 2 and all(w in common for w in words):
        return False
    return bool(re.search(rf"(?<!\w){re.escape(x)}(?!\w)", text))


def main() -> int:
    with (HERE / "data/headers.jsonl").open() as f:
        rows = [json.loads(line) for line in f]
    text = history()
    probe = " ".join(text.split()[-9:-1])  # the search must find it
    if not search([{"id": "probe", "headers": [["Subject", probe]]}], text):
        print("check_private: the search does not find a planted value", file=sys.stderr)
        return 2
    hits = search(rows, text)
    for h in hits:
        print(f"PRIVATE VALUE IN HISTORY: {h}", file=sys.stderr)
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
