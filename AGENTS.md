# automated-mail

One detector of automatic mail, from headers only, for mailauto and majordomo. Work follows `plan-automated-mail-headers.md` (`plan.py --help`).

- This repository is public. `data/` holds the headers of real private mail: never committed, and no address, subject or other header value is
  printed or read into a session. Counts, header names and row ids only. Test fixtures are invented.
- `build_data.py` rebuilds the data; it needs the mail store, so it runs outside the nono sandbox.
