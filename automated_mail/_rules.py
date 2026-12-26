"""The rules: one table of headers, read by `signals` and summed up by `classify`."""

from __future__ import annotations

import email.utils
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from email.message import Message
from enum import StrEnum


class Kind(StrEnum):
    """What an automatic mail is, most telling first: a verdict takes the first kind found."""

    AUTO_REPLY = "auto_reply"
    BOUNCE = "bounce"
    CALENDAR = "calendar"
    LIST = "list"
    ROBOT = "robot"
    SERVICE = "service"


class Strength(StrEnum):
    """`strong`: no person wrote this to its reader. `weak`: sent by a service."""

    STRONG = "strong"
    WEAK = "weak"


@dataclass(frozen=True)
class Signal:
    """One header that says "automatic". `header` is in lower case, `value` is unfolded."""

    kind: Kind
    strength: Strength
    header: str
    value: str


@dataclass(frozen=True)
class Verdict:
    """`automatic`: there is a strong signal. `kind` and `reason` come from the most telling
    signal, also when it is weak; they are None without any signal."""

    automatic: bool
    kind: Kind | None
    reason: str | None
    signals: tuple[Signal, ...]


# Set by the services that send campaigns and receipts, whoever the author is.
CAMPAIGN_HEADERS = frozenset(
    {
        "feedback-id",
        "x-campaign",
        "x-campaign-id",
        "x-campaignid",
        "x-csa-complaints",
        "x-mailgun-sid",
        "x-mailin-campaign",
        "x-mc-user",
        "x-sg-eid",
    }
)
_LIST_HEADERS = frozenset({"list-id", "list-post", "list-unsubscribe"})

# The presence of these is enough, whatever the value.
_PRESENT: dict[str, tuple[Kind, Strength]] = {
    "x-autoreply": (Kind.AUTO_REPLY, Strength.STRONG),
    "x-autorespond": (Kind.AUTO_REPLY, Strength.STRONG),
    "x-failed-recipients": (Kind.BOUNCE, Strength.STRONG),
    "list-id": (Kind.LIST, Strength.STRONG),
    "list-post": (Kind.LIST, Strength.STRONG),
    "list-unsubscribe": (Kind.SERVICE, Strength.WEAK),
    "x-auto-response-suppress": (Kind.SERVICE, Strength.WEAK),
    **{h: (Kind.SERVICE, Strength.WEAK) for h in CAMPAIGN_HEADERS},
}

_BOUNCER = re.compile(r"(^|[.\-_])(mailer-daemon|postmaster)([.\-_@]|$)", re.I)
_NO_REPLY = r"no[-_.]?reply|do[-_.]?not[-_.]?reply"
_ROBOT = re.compile(rf"(^|[.\-_])({_NO_REPLY}|bounces?|notifications?|newsletter)([.\-_@]|$)", re.I)
_NO_REPLY_START = re.compile(rf"(^|<)({_NO_REPLY})\b", re.I)
_COMMENT = re.compile(r"\([^()]*\)")
_ANGLE = re.compile(r"<([^<>\s]+@[^<>\s]+)>")


def is_no_reply(sender: str) -> bool:
    """Does this From header, or its address, start with "no-reply" or "do-not-reply"?"""
    return bool(_NO_REPLY_START.search(sender))


def signals(msg: Message | Mapping[str, str]) -> list[Signal]:
    """Every header of `msg` that says "automatic", in the order of the mail. Empty: nothing says
    so.

    `msg` is an `email.message.Message` or a mapping of header names, in any case, to their values.
    """
    out = []
    for name, raw in _items(msg):
        value = " ".join(str(raw).split())
        found = _signal(name.lower(), value)
        if found:
            out.append(Signal(*found, name.lower(), value))
    return out


def classify(
    msg: Message | Mapping[str, str], *, person_domains: Collection[str] = frozenset()
) -> Verdict:
    """The verdict on `msg`.

    `person_domains`: sender domains (exact, lower case) that put list and campaign headers on
    personal mail, such as platforms for AI agents. Those headers are ignored for them; the others
    still count.
    """
    found = signals(msg)
    if person_domains and _domain(msg) in person_domains:
        found = [s for s in found if s.header not in _LIST_HEADERS | CAMPAIGN_HEADERS]
    if not found:
        return Verdict(False, None, None, ())
    order = list(Kind)
    top = min(found, key=lambda s: (s.strength is Strength.WEAK, order.index(s.kind)))
    reason = f"{top.kind}: {top.header}"
    return Verdict(top.strength is Strength.STRONG, top.kind, reason, tuple(found))


def _items(msg: Message | Mapping[str, str]) -> Iterable[tuple[str, object]]:
    # raw_items: the modern email policies parse each value on access, and raise on some malformed
    # ones.
    return msg.raw_items() if isinstance(msg, Message) else msg.items()


def _signal(name: str, value: str) -> tuple[Kind, Strength] | None:
    low = value.lower()
    if name == "x-auto-response-suppress" and low == "none":  # Exchange: suppress nothing
        return None
    if name in _PRESENT:
        return _PRESENT[name]
    if name == "auto-submitted":  # RFC 3834: a keyword, then optional parameters; comments anywhere
        keyword = _COMMENT.sub(" ", low).partition(";")[0].strip()
        return (Kind.AUTO_REPLY, Strength.STRONG) if keyword not in ("", "no") else None
    if name == "precedence":
        if low.startswith(("bulk", "list", "junk")):
            return Kind.LIST, Strength.STRONG
        return (Kind.AUTO_REPLY, Strength.STRONG) if low.startswith("auto_reply") else None
    if name == "return-path":
        return (Kind.BOUNCE, Strength.STRONG) if low == "<>" else None
    if name == "content-type":
        return (Kind.CALENDAR, Strength.STRONG) if "text/calendar" in low else None
    if name == "content-class":
        is_item = low.startswith("urn:content-classes:calendar")
        return (Kind.CALENDAR, Strength.STRONG) if is_item else None
    if name == "from":
        address = _address(value)
        if _BOUNCER.search(address):
            return Kind.BOUNCE, Strength.STRONG
        return (Kind.ROBOT, Strength.STRONG) if _ROBOT.search(address) else None
    return None


def _address(value: str) -> str:
    address = email.utils.parseaddr(value)[1]
    if "@" not in address and (m := _ANGLE.search(value)):  # an unquoted comma in the display name
        return m[1]
    return address


def _domain(msg: Message | Mapping[str, str]) -> str:
    sender = next((str(v) for k, v in _items(msg) if k.lower() == "from"), "")
    return _address(" ".join(sender.split())).rpartition("@")[2].strip().lower()
