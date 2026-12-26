#!/usr/bin/env python3
"""Score the rules on the operator's labels (label.py): counts and rates only, never a header value.

The labelled mails are a stratified sample of the last month, so each one counts for the mails of
its stratum: size of the stratum / labels in it. A label settled by rule is used only for the mails
the operator replied to; the audit answers stand for the rest of the mails settled as automatic.
Mails labelled "unsure" are left out. Exit 1 when the target of the plan is missed, 2 without
enough labels.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Callable
from typing import Any

import compare
import label
from automated_mail import classify, signals

Row = dict[str, Any]
Rule = Callable[[Row], bool]


def rate(
    rows: list[tuple[float, Row]], of: Callable[[Row], bool], having: Rule
) -> tuple[float, int]:
    """The weighted share of `having` among the rows where `of` holds, and their number."""
    base = [(w, r) for w, r in rows if of(r)]
    total = sum(w for w, _ in base)
    return (sum(w for w, r in base if having(r)) / total if total else float("nan")), len(base)


def weigh(rows: list[Row], labels: dict[str, Row]) -> list[tuple[float, Row]]:
    """The usable labelled rows, each with the number of mails it stands for and its `label`."""
    size = Counter(label.stratum(r) for r in rows)
    used = [
        {**r, "label": labels[r["id"]]["label"], "stratum": label.stratum(r)}
        for r in rows
        if (lab := labels.get(r["id"]))
        and lab["label"] != "unsure"
        and (lab["by"] == "operator" or lab["label"] == "personal")
    ]
    n = Counter(r["stratum"] for r in used)
    return [(size[r["stratum"]] / n[r["stratum"]], r) for r in used]


def main() -> int:
    with label.DATA.open() as f:
        rows = [r for r in map(json.loads, f) if r["set"] == "period"]
    labels = label.load_labels()
    ask, _, _ = label.draw(rows)
    missing = sum(r["id"] not in labels for r in ask)
    if missing:
        print(f"score: {missing} of {len(ask)} mails not labelled yet", file=sys.stderr)
        return 2
    old_mailauto, old_majordomo = compare.old_rules()

    def as_dict(r: Row) -> dict[str, str]:
        return {k.lower(): v for k, v in r["headers"]}

    rules: dict[str, Rule] = {
        "library, strong": lambda r: classify(as_dict(r)).automatic,
        "library, any signal": lambda r: bool(signals(as_dict(r))),
        "old mailauto": lambda r: old_mailauto(r["headers"]),
        "old majordomo": lambda r: old_majordomo(r["headers"]),
    }
    weighted = weigh(rows, labels)
    out = {}
    for name, rule in rules.items():
        precision, n = rate(weighted, rule, lambda r: r["label"] in label.NOT_PERSONAL)
        recall, m = rate(weighted, lambda r: r["label"] in label.NOT_PERSONAL, rule)
        out[name] = {
            "precision": round(precision, 4),
            "flagged_labels": n,
            "recall": round(recall, 4),
            "automatic_labels": m,
        }
        print(json.dumps({"rule": name, **out[name]}))
    wrong = [
        r["id"] for _, r in weighted if rules["library, strong"](r) and r["label"] == "personal"
    ]
    missed = [
        r["id"] for _, r in weighted if r["label"] in label.NOT_PERSONAL and not signals(as_dict(r))
    ]
    print(json.dumps({"strong_but_personal": wrong, "automatic_without_signal": missed}))
    best_old = max(out["old mailauto"]["recall"], out["old majordomo"]["recall"])
    met = (
        out["library, strong"]["precision"] >= 0.99
        and out["library, any signal"]["recall"] > best_old
    )
    return 0 if met else 1


if __name__ == "__main__":
    raise SystemExit(main())
