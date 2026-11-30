# CHORES.md

**Purpose:** mechanical maintenance tasks that keep the repository healthy and
ready for releases, without rediscovering them each time.

**When to run:** when the maintainer says "do CHORES.md".

---

### Tasks:

* Bump the version by continuing the **fourth** digit of the current line
  (`1.0.0.0` → `1.0.0.1` → `1.0.0.2`), never by raising the second or third
  digit on your own initiative — see `AGENTS.md` → *Version bumping*. A
  published version anchors the line; never move to a lower one.
  The version lives in `custom_components/sdr_rf/manifest.json`.
* Append to the branch timeline `docs/<branch>-<A.B.C>.x.md` (same first three
  segments as the version). Patches in one line append a section; they do not
  start a new file.
* Update `README.md` with anything a user would notice — new option, changed
  default, new limit, changed requirement — and keep its limits section honest
  about what has been tested on real air.
* Run both test suites and the linter before releasing:

  ```bash
  python tests/test_demod.py
  python tests/test_rtl_tcp.py
  python -m pyflakes custom_components/sdr_rf/*.py tests/*.py
  ```

* Check that `custom_components/sdr_rf/strings.json` and
  `custom_components/sdr_rf/translations/en.json` are identical; CI compares
  them through hassfest.
* If the flow or the entity gained or lost a field, update `README.md`, the
  `data_description` strings and `AGENTS.md` together — three places, one
  change.
* Create the GitHub release (tag `v<version>`) so HACS offers it. A release
  without a tag is invisible to users.

---

**Note to Agent:** these are routine but necessary. Do them completely, then
return to the previous work with the same focus.
