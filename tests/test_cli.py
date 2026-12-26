"""The command, on the invented mails."""

from __future__ import annotations

import io
import json
from pathlib import Path

from automated_mail import _cli

FIXTURES = Path(__file__).parent / "fixtures"


def test_text(capsys):
    assert _cli.main([str(FIXTURES / "robot.eml")]) == 0
    assert capsys.readouterr().out == (
        "automatic (robot: from)\n  strong robot  from: Shop <no-reply@shop.example>\n"
    )
    assert _cli.main([str(FIXTURES / "personal.eml")]) == 0
    assert capsys.readouterr().out == "not automatic\n"


def test_json(capsys):
    assert _cli.main([str(FIXTURES / "service.eml"), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["automatic"], out["kind"]) == (False, "service")
    assert [s["header"] for s in out["signals"]] == ["list-unsubscribe", "feedback-id"]


def test_person_domain(capsys):
    args = [str(FIXTURES / "service.eml"), "--person-domain", "Uni.example"]
    assert _cli.main(args) == 0
    assert capsys.readouterr().out == "not automatic\n"


def test_stdin(capsys, monkeypatch):
    raw = io.TextIOWrapper(io.BytesIO((FIXTURES / "list.eml").read_bytes()))
    monkeypatch.setattr("sys.stdin", raw)
    assert _cli.main(["-", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["kind"] == "list"


def test_missing_file(capsys):
    assert _cli.main(["/nonexistent.eml"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "nonexistent.eml" in err
