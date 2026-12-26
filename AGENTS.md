# automated-mail

One detector of automatic mail, from headers only, for mailauto and majordomo. Work follows `plan-automated-mail-headers.md` (`plan.py --help`).

- This repository is public. `data/` holds the headers of real private mail: never committed, and no address, subject or other header value is
  printed or read into a session. Counts, header names and row ids only. Test fixtures are invented.
- `build_data.py` rebuilds the data; it needs the mail store, so it runs outside the nono sandbox.
- Before every push: `python check_private.py` (no header value of `data/` in the history). After a change of the rules: `python compare.py`.
- `label.py` shows private mail: only the operator runs it, in their own terminal. `python3 label.py --counts` is safe for a session.
