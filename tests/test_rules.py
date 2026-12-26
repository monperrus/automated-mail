"""The rules, one invented mail per kind, then the edge cases of each header."""

from __future__ import annotations

import email
import email.policy
from email.message import Message
from pathlib import Path

import pytest

from automated_mail import CAMPAIGN_HEADERS, Kind, Strength, classify, is_no_reply, signals

FIXTURES = Path(__file__).parent / "fixtures"
POLICIES = [email.policy.compat32, email.policy.default]


@pytest.mark.parametrize("policy", POLICIES, ids=["compat32", "default"])
@pytest.mark.parametrize(
    "name,automatic,kind,headers",
    [
        ("personal", False, None, []),
        ("auto_reply", True, "auto_reply", ["auto-submitted"]),
        ("bounce", True, "bounce", ["from", "return-path", "x-failed-recipients"]),
        ("calendar", True, "calendar", ["content-class", "content-type"]),
        ("list", True, "list", ["list-id", "list-post", "precedence"]),
        ("robot", True, "robot", ["from"]),
        ("service", False, "service", ["feedback-id", "list-unsubscribe"]),
        ("no_from", False, None, []),
        ("rfc3834_no_comment", False, None, []),
        ("folded", True, "auto_reply", ["auto-submitted"]),
        ("repeated", True, "auto_reply", ["auto-submitted"]),
    ],
)
def test_fixture(name, automatic, kind, headers, policy):
    msg = email.message_from_bytes((FIXTURES / f"{name}.eml").read_bytes(), policy=policy)
    v = classify(msg)
    assert (v.automatic, v.kind) == (automatic, kind)
    assert sorted(s.header for s in v.signals) == headers
    assert v.reason == (f"{kind}: {v.reason.split(': ')[1]}" if kind else None)


@pytest.mark.parametrize(
    "header,value,kind",
    [
        # RFC 3834, section 5: a keyword, optional parameters, comments
        ("Auto-Submitted", "auto-generated", "auto_reply"),
        ("Auto-Submitted", "auto-replied", "auto_reply"),
        ("Auto-Submitted", 'Auto-Notified; owner-email="a@b.example"', "auto_reply"),
        ("Auto-Submitted", "x-extension", "auto_reply"),
        ("Auto-Submitted", "(sent by a script) auto-generated", "auto_reply"),
        ("Auto-Submitted", "no", None),
        ("Auto-Submitted", " NO ", None),
        ("Auto-Submitted", "no (written by hand)", None),
        ("Auto-Submitted", "", None),
        ("X-Autoreply", "yes", "auto_reply"),
        ("X-Autorespond", "", "auto_reply"),
        ("Precedence", "auto_reply", "auto_reply"),
        ("Precedence", "Bulk", "list"),
        ("Precedence", "list", "list"),
        ("Precedence", "junk", "list"),
        ("Precedence", "first-class", None),
        ("Return-Path", "<>", "bounce"),
        ("Return-Path", "<ada@uni.example>", None),
        ("X-Failed-Recipients", "x@gone.example", "bounce"),
        ("List-Id", "<x.example>", "list"),
        ("List-Post", "NO", "list"),
        ("List-Unsubscribe", "<mailto:u@x.example>", "service"),
        ("X-Auto-Response-Suppress", "OOF", "service"),
        ("Content-Type", "TEXT/CALENDAR; method=REPLY", "calendar"),
        ("Content-Type", "text/plain", None),
        ("Content-Class", "urn:content-classes:calendarmessage", "calendar"),
        ("Content-Class", "urn:content-classes:message", None),
        ("Subject", "Automatic reply: no-reply bounce newsletter", None),
    ],
)
def test_header(header, value, kind):
    for name in (header, header.upper(), header.lower()):
        msg = Message()
        msg[name] = value
        for m in (msg, {name: value}):
            found = signals(m)
            assert [s.kind for s in found] == ([kind] if kind else [])
            assert all(s.header == header.lower() for s in found)
            assert classify(m).automatic is (kind not in (None, "service"))


@pytest.mark.parametrize("header", sorted(CAMPAIGN_HEADERS))
def test_campaign_header_is_weak(header):
    [s] = signals({header: "1"})
    assert (s.kind, s.strength) == (Kind.SERVICE, Strength.WEAK)
    assert not classify({header: "1"}).automatic


@pytest.mark.parametrize(
    "sender,kind",
    [
        ("noreply@x.example", "robot"),
        ("No_Reply@x.example", "robot"),
        ("jobs-no-reply@x.example", "robot"),
        ("Shop <no-reply+a1b2@x.example>", "robot"),
        ("jobs-noreply+a1b2@x.example", "robot"),
        ("noreplying+a1b2@x.example", None),
        ("do-not-reply@x.example", "robot"),
        ("donotreply@x.example", "robot"),
        ("Site <notifications@x.example>", "robot"),
        ("news <weekly.newsletter@x.example>", "robot"),
        ("bounces+12@x.example", None),  # a plus is no separator: rare in a From header
        ("postmaster@x.example", "bounce"),
        ("Mailer <MAILER-DAEMON@x.example>", "bounce"),
        ("Doe, Jane <no-reply@x.example>", "robot"),
        ("no-reply <jane@x.example>", None),
        ("Jane Newsletter <jane@x.example>", None),
        ("ebouncer@x.example", None),
        ("", None),
        ("not an address", None),
    ],
)
def test_sender(sender, kind):
    assert [s.kind for s in signals({"from": sender})] == ([kind] if kind else [])


def test_strong_signal_wins_and_all_are_kept():
    v = classify(
        {"feedback-id": "1", "from": "no-reply@x.example", "auto-submitted": "auto-replied"}
    )
    assert (v.automatic, v.kind, v.reason) == (True, "auto_reply", "auto_reply: auto-submitted")
    assert [s.header for s in v.signals] == ["feedback-id", "from", "auto-submitted"]


def test_value_is_unfolded():
    assert signals({"list-id": "Garden\r\n\t<g.example>"})[0].value == "Garden <g.example>"


@pytest.mark.parametrize(
    "sender,ignored",
    [
        ("Bot <b@agents.example>", True),
        ("Bot <B@AGENTS.example>", True),
        ("b@sub.agents.example", False),
        ("b@agents.example.evil.example", False),
        ("agents.example <b@evil.example>", False),
        ("", False),
    ],
)
def test_person_domains(sender, ignored):
    domains = frozenset({"agents.example"})
    for h in ("list-id", "list-post", "list-unsubscribe", "feedback-id"):
        found = classify({"from": sender, h: "x"}, person_domains=domains).signals
        assert (found == ()) is ignored
    for h, value in (
        ("precedence", "bulk"),
        ("x-auto-response-suppress", "OOF"),
        ("auto-submitted", "auto-replied"),
        ("return-path", "<>"),
    ):
        assert classify({"from": sender, h: value}, person_domains=domains).signals


@pytest.mark.parametrize(
    "sender,expected",
    [
        ("no-reply@x.example", True),
        ("Shop <noreply@x.example>", True),
        ("No-Reply Team <a@x.example>", True),
        ("do_not_reply@x.example", True),
        ("jobs-no-reply@x.example", False),
        ("noreplying@x.example", False),
        ("", False),
    ],
)
def test_is_no_reply(sender, expected):
    assert is_no_reply(sender) is expected


def test_malformed_mail_does_not_raise():
    raw = b"From: \xff\xfe <a@\xff>, ,\nContent-Type: ;;\nAuto-Submitted\nList-Id: \xe9\n\n"
    for policy in POLICIES:
        assert isinstance(signals(email.message_from_bytes(raw, policy=policy)), list)
