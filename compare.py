#!/usr/bin/env python3
"""Old rules against the library, on private mail: exit 0 when every difference is explained.

The old functions of mailauto and majordomo are taken from pinned commits, and run next to the
policy that each project builds on the library (`new_mailauto`, `new_majordomo`). Prints counts,
header names and the row ids of unexplained differences: never a header value. Run it with the
library installed: python compare.py
"""

from __future__ import annotations

import ast
import email.utils
import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from automated_mail import CAMPAIGN_HEADERS, Kind, Signal, classify, is_no_reply, signals

HERE = Path(__file__).resolve().parent
DATA = HERE / "data/headers.jsonl"
MAILAUTO = (HERE.parent / "email-automation", "abfd6af", "mailauto/_filter.py")
MAJORDOMO = (Path.home() / "workspace/majordomo", "4a76b02", "agent.py")
PERSON_DOMAINS = frozenset({"agent.qq.com"})

# Headers of the library that a project did not look at: a mail found only through them is a gain.
NEW_FOR_MAILAUTO = CAMPAIGN_HEADERS | {
    "list-post",
    "x-autoreply",
    "x-autorespond",
    "x-failed-recipients",
    "return-path",
    "precedence",
}

WIDER_NO_REPLY = re.compile(r"no[_.]reply|do[-_.]?not[_.]?reply|do[_.]?not[-_.]?reply", re.I)


def old(source: tuple[Path, str, str], names: set[str], env: dict[str, Any]) -> SimpleNamespace:
    """The named top-level definitions of a file at a pinned commit, without its imports."""
    repo, commit, path = source
    text = subprocess.run(
        ["git", "-C", str(repo), "show", f"{commit}:{path}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    body = [
        n
        for n in ast.parse(text).body
        if getattr(n, "name", None) in names
        or isinstance(n, ast.Assign)
        and getattr(n.targets[0], "id", None) in names
    ]
    if len(body) != len(names):
        raise SystemExit(f"compare: {path}@{commit}: some of {sorted(names)} not found")
    future = ast.parse("from __future__ import annotations").body
    exec(compile(ast.Module(future + body, []), path, "exec"), env)
    return SimpleNamespace(**{n: env[n] for n in names})


def new_mailauto(headers: dict[str, str], sender: str) -> str | None:
    """The header rules of mailauto's `skip_reason` on the library: skip on any signal."""
    found = {s.header: s for s in signals({**headers, "from": sender})}
    if "list-id" in found or "list-unsubscribe" in found:
        return "mailing list"
    if "precedence" in found and found["precedence"].kind is Kind.LIST:
        return "bulk precedence"
    if "auto-submitted" in found:
        return f"auto-submitted: {found['auto-submitted'].value.lower()}"
    if "x-auto-response-suppress" in found:
        return "auto-response suppressed"
    if not sender:
        return "no sender"
    if "from" in found:
        return "robot sender"
    if "content-type" in found or "content-class" in found:
        return "calendar item"
    return classify(headers).reason


def counts_for_majordomo(s: Signal) -> bool:
    """Majordomo's policy of today: no sender name, calendar, List-Post or campaign header."""
    return s.kind in (
        Kind.AUTO_REPLY,
        Kind.BOUNCE,
        Kind.LIST,
        Kind.SERVICE,
    ) and s.header not in CAMPAIGN_HEADERS | {"from", "list-post"}


def new_majordomo(msg: Message) -> bool:
    return any(map(counts_for_majordomo, classify(msg, person_domains=PERSON_DOMAINS).signals))


def explain_mailauto(before: str | None, after: str | None, headers: dict[str, str]) -> str | None:
    found = {s.header for s in signals(headers)}
    if before is None and after and found and found <= NEW_FOR_MAILAUTO:
        return "found through a header that mailauto did not read: " + after.partition(": ")[2]
    if before is None and after == "robot sender" and WIDER_NO_REPLY.search(headers["from"]):
        return "sender spelled no_reply, no.reply, do_not_reply...: majordomo's pattern knew them"
    if before is None and after == "robot sender" and re.search(r"reply\+", headers["from"], re.I):
        return "sender no-reply+tag: majordomo's pattern knew them"
    return explain_no(before is not None, after is not None, headers.get("auto-submitted"))


def explain_majordomo(before: bool, after: bool, msg: Message) -> str | None:
    for name in ("Precedence", "Auto-Submitted"):
        if not before and after and len(msg.get_all(name, [])) > 1:
            return f"repeated {name}: majordomo read the first one only"
    if (
        not before
        and after
        and re.match(r"\s*(bulk|list|junk|auto_reply)\W", msg.get("Precedence") or "")
    ):
        return "Precedence with text after the keyword"
    return explain_no(before, after, msg.get("Auto-Submitted"))


def explain_no(before: bool, after: bool, value: str | None) -> str | None:
    if before and not after and re.match(r"\s*no\s*[;(]", value or "", re.I):
        return "Auto-Submitted: no, with a parameter or comment, means not automatic (RFC 3834)"
    return None


def cases() -> Iterator[tuple[str, list[tuple[str, str]]]]:
    """Invented mails: each header of majordomo's tests, alone and from its allowed domain."""
    pairs = [
        ("Subject", "x"),
        ("Auto-Submitted", "auto-generated"),
        ("Auto-Submitted", "auto-replied"),
        ("Auto-Submitted", "no"),
        ("AUTO-SUBMITTED", "Auto-Replied"),
        ("Precedence", "bulk"),
        ("Precedence", "list"),
        ("Precedence", "junk"),
        ("Precedence", "auto_reply"),
        ("X-Autoreply", "yes"),
        ("X-Autorespond", "yes"),
        ("X-Auto-Response-Suppress", "OOF"),
        ("List-Id", "<l.example>"),
        ("List-Unsubscribe", "<mailto:u@l.example>"),
        ("X-Failed-Recipients", "x@l.example"),
        ("Return-Path", "<>"),
        ("Return-Path", "<a@l.example>"),
    ]
    senders = (
        "A <a@l.example>",
        "A <A@Agent.QQ.com>",
        "x@sub.agent.qq.com",
        "agent.qq.com <x@l.example>",
        "no-reply@l.example",
        "Do Not Reply <do_not_reply@l.example>",
        None,
    )
    for i, pair in enumerate(pairs):
        for j, sender in enumerate(senders):
            yield f"case-{i}-{j}", ([("From", sender)] if sender else []) + [pair]


def compare(
    rows: list[tuple[str, str, list[tuple[str, str]]]],
    skip: Callable[..., str | None],
    auto: Callable[..., bool],
    no_reply: re.Pattern[str],
) -> tuple[Counter[str], list[str]]:
    """Counts of the outcomes, and the unexplained differences."""
    n: Counter[str] = Counter()
    bad = []

    def record(where: str, row_id: str, before: object, after: object, why: str | None) -> None:
        n[f"{where}: {'automatic' if before else 'not automatic'} for the old rules"] += 1
        if before != after:
            n[
                f"{where}: {'gained' if not before else 'lost' if not after else 'changed'}: {why}"
            ] += 1
            if why is None:
                bad.append(f"{where} {row_id}")

    for name, row_id, headers in rows:
        msg, fake = message(headers), for_mailauto(headers)
        flat, sender, whole = fake.headers, fake.from_addr, str(msg.get("From") or "")
        b, a = skip(fake, deny=set()), new_mailauto(flat, sender)
        record(f"{name} mailauto", row_id, b, a, explain_mailauto(b, a, {**flat, "from": sender}))
        x, y = auto(msg), new_majordomo(msg)
        record(f"{name} majordomo headers", row_id, x, y, explain_majordomo(x, y, msg))
        p, q = bool(no_reply.search(whole)), is_no_reply(whole)
        record(f"{name} majordomo no-reply", row_id, p, q, None)
    return n, bad


Headers = list[tuple[str, str]]


def load_old() -> tuple[SimpleNamespace, SimpleNamespace]:
    """The old rules of mailauto and of majordomo."""
    config = SimpleNamespace(OWN_ADDRESSES=frozenset())
    mailauto = old(
        MAILAUTO,
        {"ROBOT_RE", "MAX_RECIPIENTS", "skip_reason"},
        {"re": re, "UTC": UTC, "datetime": datetime, "timedelta": timedelta, "_config": config},
    )
    majordomo = old(
        MAJORDOMO,
        {
            "NO_REPLY_RE",
            "AUTO_REPLY_PRECEDENCE",
            "LIST_HEADER_ALLOWED_SENDER_DOMAINS",
            "_LIST_HEADERS",
            "_sender_domain",
            "is_auto_reply_email",
        },
        {"re": re, "email": email},
    )
    return mailauto, majordomo


def message(headers: Headers) -> Message:
    msg = Message()
    for k, v in headers:
        msg[k] = v
    return msg


def for_mailauto(headers: Headers) -> SimpleNamespace:
    """The mail as mailauto's parser gives it, reduced to what the header rules read."""
    whole = str(message(headers).get("From") or "")
    return SimpleNamespace(
        headers={k.lower(): v for k, v in headers},
        from_addr=email.utils.parseaddr(" ".join(whole.split()))[1].lower(),
        body="x",
        recipients=[],
        date=None,
    )


def old_rules() -> tuple[Callable[[Headers], bool], Callable[[Headers], bool]]:
    """Does each project, before the library, call a mail with these headers automatic?"""
    mailauto, majordomo = load_old()

    def by_majordomo(headers: Headers) -> bool:
        msg = message(headers)
        named = majordomo.NO_REPLY_RE.search(str(msg.get("From") or ""))
        return bool(named or majordomo.is_auto_reply_email(msg))

    return lambda h: mailauto.skip_reason(for_mailauto(h), deny=set()) is not None, by_majordomo


def main() -> int:
    mailauto, majordomo = load_old()
    rows = [("cases", i, h) for i, h in cases()]
    with DATA.open() as f:
        for r in map(json.loads, f):
            rows.append((r["set"], r["id"], [(k, v) for k, v in r["headers"]]))
    n, bad = compare(
        rows, mailauto.skip_reason, majordomo.is_auto_reply_email, majordomo.NO_REPLY_RE
    )
    for k, c in sorted(n.items()):
        print(f"{c:6} {k}")
    for b in bad[:50]:
        print(f"UNEXPLAINED {b}", file=sys.stderr)
    print(f"{len(rows)} mails, {len(bad)} unexplained differences")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
