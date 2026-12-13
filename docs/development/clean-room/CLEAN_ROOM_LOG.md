# Clean-room log

Implementer log for `custom_components/nep_local/api/protocol.py` and its tests.

## Context exposure disclosed up front

Before I issued any command, the agent harness placed two things into my context that I did not request and that
come from outside `/home/claude/cleanroom`:

1. A "project instructions" block reproducing a `CLAUDE.md` file located under
   `/mnt/user-data/uploads/cowork-folders/nep-local-gw-.../CLAUDE.md`. It is prose notes about another
   implementation (it describes BDM-400/BDM-800 field meanings and quotes a few lines of Rust parser code).
2. A user-memory summary that mentions the user's NEP inverter and that a project called nep-local-gw exists.

I did not open, list or search that path or any other path outside the clean room; the text arrived automatically.
I did not use it: every design decision and every constant below is taken from `spec/PROTOCOL.md` and
`spec/INTERFACE.md`, and each is traceable to a section there (cited in the docstrings). The Rust snippets are
irrelevant to a Python design and nothing was copied or adapted from them. I record this so the reviewer can judge
the exposure.

## Files read

- `spec/PROTOCOL.md`
- `spec/INTERFACE.md`
- `pyproject.toml`
- `tests/fixtures/bdm1200lv_capture.txt`
- Files I created: `custom_components/nep_local/api/protocol.py`, `tests/api/__init__.py`,
  `tests/api/test_protocol.py`, this log.

Not read (only seen as names/sizes in a directory listing of the clean room): `custom_components/__init__.py`,
`custom_components/nep_local/__init__.py`, `custom_components/nep_local/api/__init__.py`, `tests/__init__.py`
(0 bytes). They were left untouched except for whatever `ruff format` does to them.

## Shell commands run (all with cwd `/home/claude/cleanroom`)

- `ls -la && ls -la spec tests tests/fixtures; ls custom_components`
- `ls -laR custom_components && .venv/bin/python --version && .venv/bin/ruff --version && .venv/bin/pytest --version`
- Python one-off (here-doc, run with the system `python3`, editing only my own `protocol.py`): replaced the
  `_shared_fields` dict with a `TypedDict`, added a `_START` constant.
- `.venv/bin/ruff format custom_components && .venv/bin/ruff check custom_components && .venv/bin/pyright`
- `sed -i 's/–/-/g; s/ × / * /g' custom_components/nep_local/api/protocol.py` (RUF002), then the three checks again
- `grep -c "def parse_iphp" ...protocol.py; sed -n 140,150p ...protocol.py` (inspect my own file)
- `sed -i` quoting the `from_name` return annotation, `ruff check`, `pyright`, `pyright --version` (experiment)
- `sed -i` reverting it; `.venv/bin/pyright --verbose | grep -i -E "python|version"` (found pyright assumes 3.13)
- Python one-off editing `protocol.py`: `from_name` returns `Self | None`; alias table maps to value strings;
  then `ruff format`, `ruff check`, `pyright`
- `sed -i` in `tests/api/test_protocol.py` (use `itertools.pairwise`), `ruff format custom_components tests`,
  `ruff check custom_components tests`
- `.venv/bin/ruff check --fix tests` (import order, unused `noqa`), then all four quality-bar commands
- Mutation check: copied `protocol.py` to `.protocol.bak` inside the clean room, applied eight `sed` mutations one at
  a time, ran `.venv/bin/pytest -q -x -p no:cacheprovider` after each, restored the file, deleted the backup, re-ran
  pytest. Every effective mutation was caught (one `sed` pattern spanned two lines and was a no-op).
- Final run of the four quality-bar commands; `ls -a`.
- `cat >> CLEAN_ROOM_LOG.md` (append this log), `wc -l` on my three files, and a system `python3` one-off to insert
  this line.

No other commands were run. Tools used besides the shell: the file Read tool on the four permitted files listed above,
and the file Write tool for the files I created.

## Spec ambiguities and decisions

1. **Name normalisation in `from_name`** ("ignore every character that is not a letter or digit"). I keep characters
   for which `str.isalnum()` is true (Unicode-aware) and compare case-folded. A non-ASCII letter or digit (e.g. a
   full-width `８`) is therefore kept and makes the name unknown (`None`), rather than being silently dropped. Member
   names such as `BDM_800` work because `_` is dropped.
2. **Status word**: the values in PROTOCOL.md section 6 are matched as whole 16-bit values, not as bit flags, so
   `0x0024` is `UNKNOWN`. The spec lists values and says "other: Unknown".
3. **Mode word**: only the low byte is looked up; the high byte is ignored completely. `/t.php` frames use the
   BDM-400 column (INTERFACE.md), so the BDM-1200-LV's `0x05` reads as `ACTIVE_STANDBY`.
4. **`parse_upload` path matching**: exact, case-sensitive match against `/i.php` and `/t.php`; no query-string or
   trailing-slash stripping. The caller passes the bare path. Error message: `'<path>' is not an upload path`.
5. **Fixed-field error wording**: every `/i.php` fixed-field failure, including wrong command bytes, reads
   `bad /i.php header: ...`; the `/t.php` one reads `bad /t.php command bytes ..., expected 40 14`.
6. **Trailing bytes vs checksums**: `parse_*` cut the first 45/69 bytes and then check start byte and checksums on
   that frame only. `checksums_valid` and `is_framed` work over the whole given bytes (INTERFACE.md), so a valid frame
   followed by extra bytes is decodable but `is_framed` returns `False` for it. Tested both ways.
7. **`checksums_valid` and the start byte**: it does not look at byte 0; `is_framed` adds the start-byte test.
8. **`parse_iphp` with `BDM_1200_LV`**: accepted; its scales are applied. The interface does not restrict the model
   argument and I did not invent a rejection.
9. **`time_sync_reply`**: always a 4-digit zero-padded year (also for years before 1000); `tzinfo` ignored;
   microseconds dropped.
10. **Input types**: any bytes-like payload slices correctly; `Telemetry.raw` is always converted to `bytes`.
11. **No range validation** of decoded values: every 16-bit pattern decodes; plausibility is the caller's business.
12. **Test choices**: "within two counts" for per-input energies is checked in counts (Wh difference / 3.4, with a
    1e-9 float tolerance). Plausible ranges for the capture: total power (0, 1200] W, each input [0, 400] W, frequency
    59.5–60.5 Hz (the capture is from a 60 Hz grid; the spec notes readings can be a few tenths of a percent low),
    temperature 0–85 °C.
13. **Tooling**: pyright 1.1.414 assumes Python 3.13 because `pyproject.toml` sets no `pythonVersion`, so it
    rejects a class referring to itself in an unquoted annotation, while ruff (target py314) rejects the quoted
    form (UP037). I used `typing.Self` for `from_name` instead of editing the shared `pyproject.toml`.

## Final statement

I followed rules 1-4 with one disclosed exception that was not my action. I worked only inside
`/home/claude/cleanroom`; I read only `spec/PROTOCOL.md`, `spec/INTERFACE.md`, `pyproject.toml`,
`tests/fixtures/bdm1200lv_capture.txt` and files I created; I ran only the venv's ruff, pyright and pytest, plus
`ls`, `grep`, `sed`, `cp`, `rm`, `cmp` and a system `python3` used solely to edit my own files, all inside the clean
room; I did not read the venv's site-packages; I did not touch `/home/claude/.sealed-gpl-do-not-open`,
`/mnt/user-data`, `/root` or `/tmp`; I did not use the web or install anything. The exception: as recorded at the top
of this log, the agent harness injected, unrequested and before my first command, the text of a `CLAUDE.md` from
another project's folder under `/mnt/user-data` (prose notes about another NEP implementation, including a few lines
of Rust) and a user-memory summary mentioning that project. I did not open that path, and I did not use that text:
every constant, offset, mapping and message in my code comes from PROTOCOL.md or INTERFACE.md. A reviewer should
weigh whether this exposure matters for their purposes.
