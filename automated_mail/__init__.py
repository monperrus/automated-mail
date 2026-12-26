"""Is this mail automatic? Decided from its headers only: no body, no network, no model.

`signals(msg)` lists what the headers say, `classify(msg)` sums it up. A *strong* signal means that
no person wrote this mail to its reader. A *weak* one means that it was sent through a service: a
person may have written it. What to do with an automatic mail is the caller's decision.
"""

from __future__ import annotations

from ._rules import (
    CAMPAIGN_HEADERS,
    Kind,
    Signal,
    Strength,
    Verdict,
    classify,
    is_no_reply,
    signals,
)

__all__ = [
    "CAMPAIGN_HEADERS",
    "Kind",
    "Signal",
    "Strength",
    "Verdict",
    "classify",
    "is_no_reply",
    "signals",
]
