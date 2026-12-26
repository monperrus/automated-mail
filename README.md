# automated-mail

Is this mail automatic? A small Python library that answers from the headers only: no body, no network, no model, no dependency.
Use it before an automatic reply, so that a program never answers a mailing list, a bounce or another program.

```sh
pip install git+https://github.com/monperrus/automated-mail
```

```python
import email
from automated_mail import classify, signals

msg = email.message_from_string("From: Shop <no-reply@shop.example>\nFeedback-ID: 1:shop\n\nHello")
v = classify(msg)
v.automatic  # True: there is a strong signal
v.reason  # 'robot: from'
[(s.kind, s.strength, s.header) for s in signals(msg)]  # every signal, for a policy of your own
```

A mapping of header names to values works too. The command prints the same verdict (header values included):

```console
$ automated-mail message.eml
automatic (robot: from)
  strong robot  from: Shop <no-reply@shop.example>
  weak service  feedback-id: 1:shop
```

`--json` prints one JSON object.

## Rules

| kind | strength | headers |
|---|---|---|
| `auto_reply` | strong | Auto-Submitted other than `no` (RFC 3834), X-Autoreply, X-Autorespond, Precedence `auto_reply` |
| `bounce` | strong | Return-Path `<>`, X-Failed-Recipients, sender mailer-daemon or postmaster |
| `calendar` | strong | Content-Type `text/calendar`, calendar Content-Class |
| `list` | strong | List-Id, List-Post, Precedence `bulk`, `list` or `junk` |
| `robot` | strong | sender address no-reply, do-not-reply, bounces, notifications, newsletter |
| `service` | weak | List-Unsubscribe, X-Auto-Response-Suppress other than `None`, Feedback-ID and the other `CAMPAIGN_HEADERS` |

- **strong**: no person wrote this to its reader. `Verdict.automatic` is true.
- **weak**: sent through a service. People also write through such services, so `automatic` stays false, and `kind` and `reason`
  are set. If a wrong automatic reply costs you more than a missed one, skip on any signal: `if v.signals:`.
- `classify(msg, person_domains={"agents.example"})` ignores List-* and campaign headers from platforms that put them on personal mail.
- `is_no_reply(sender)` looks at a From header alone.

Headers can lie or be missing: a template sent like an ordinary mail is not found.

## Development

`pip install -e '.[dev]'`, then `pytest`, `mypy automated_mail`, `ruff check .`. The fixtures in `tests/` are invented.
`build_data.py`, `label.py`, `score.py` and `compare.py` evaluate the rules on private mail that is not in this repository.
