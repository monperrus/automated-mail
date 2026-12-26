"""The evaluation programs, on invented rows."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_private  # noqa: E402
import label  # noqa: E402
import score  # noqa: E402

AUTO = [["Auto-Submitted", "auto-replied"], ["List-Id", "<l.example>"]]
ROBOT = [["From", "no-reply@x.example"]]
WEAK = [["From", "a@x.example"], ["Feedback-ID", "1"]]
PLAIN = [["From", "a@x.example"]]


def row(i: int, headers: list[list[str]], replied: bool = False) -> dict:
    return {"id": f"r{i}", "set": "period", "replied": replied, "headers": headers}


def test_strata():
    got = [label.stratum(row(0, h)) for h in (AUTO, ROBOT, WEAK, PLAIN)]
    assert got == ["settled_automatic", "one_family", "weak", "none"]
    assert label.stratum(row(0, WEAK, True)) == "replied"
    assert label.stratum(row(0, PLAIN, True)) == "settled_personal"


@pytest.fixture
def world(tmp_path, monkeypatch):
    """100 mails; the operator finds the truth of `truth`, by stratum."""
    rows = [
        row(i, h) for i, h in enumerate([AUTO] * 20 + [ROBOT] * 20 + [WEAK] * 20 + [PLAIN] * 40)
    ]
    monkeypatch.setattr(label, "DATA", tmp_path / "headers.jsonl")
    monkeypatch.setattr(label, "LABELS", tmp_path / "labels.jsonl")
    label.DATA.write_text("".join(json.dumps(r) + "\n" for r in rows))
    # The old rules need the other repositories: here, one that knows ROBOT and one that knows
    # nothing.
    monkeypatch.setattr(
        score.compare, "old_rules", lambda: (lambda h: h in (AUTO, ROBOT), lambda h: False)
    )

    def answer(truth: dict[str, str]) -> None:
        for r in label.draw(rows)[0]:
            s = label.stratum(r)
            label.save(r["id"], truth.get(s, "automatic"), "operator", s)

    return answer


def test_score_met(world, capsys):
    world({"none": "personal"})
    assert score.main() == 0
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    # 60 automatic mails: 40 have a strong signal, 20 a weak one only.
    assert (out[0]["precision"], out[0]["recall"]) == (1.0, 0.6667)
    assert (out[1]["precision"], out[1]["recall"]) == (1.0, 1.0)
    assert out[2]["recall"] == 0.6667


def test_agentic_and_spam_count_as_automatic(world, capsys):
    world({"none": "personal", "weak": "agentic", "one_family": "spam"})
    assert score.main() == 0
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert (out[1]["precision"], out[1]["recall"]) == (1.0, 1.0)


def test_score_missed_and_incomplete(world, capsys):
    assert score.main() == 2
    world({"none": "personal", "one_family": "personal"})
    assert score.main() == 1
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert out[0]["precision"] == 0.5
    assert len(out[-1]["strong_but_personal"]) == label.ASK["one_family"]


@pytest.mark.parametrize(
    "text,found",
    [
        ("seen by zorblax qwerty today", True),
        ("write to Zed@private.example now", True),
        ("zorblaxqwerty", False),
        ("nothing", False),
    ],
)
def test_private_search(text, found, monkeypatch):
    monkeypatch.setattr(check_private, "common_words", lambda: frozenset({"garden"}))
    rows = [
        row(
            1,
            [
                ["Subject", "Zorblax Qwerty"],
                ["From", "Z <zed@private.example>"],
                ["Subject", "garden"],
            ],
        )
    ]
    assert bool(check_private.search(rows, text.lower())) is found
    assert not check_private.search(rows, "a garden")
