# Interface contract for `protocol.py`

The rest of the Home Assistant integration calls the decoder through the names below. Implement exactly this public
surface; anything else is private (leading underscore) and your choice.

The module is `custom_components/nep_local/api/protocol.py`. It is plain Python 3.14 with only the standard library:
no Home Assistant imports, no third-party packages.

## Constants

| Name                     | Value                                                      |
| ------------------------ | ---------------------------------------------------------- |
| `START_BYTE`             | `0x79`                                                     |
| `IPHP_LENGTH`            | `45`                                                       |
| `TPHP_LENGTH`            | `69`                                                       |
| `BDM1200LV_WH_PER_COUNT` | `3.4` — with a docstring saying it is provisional, and why |

## Exceptions

- `ProtocolError(ValueError)`: any payload that is not a valid frame. Its message says what is wrong. These messages
  are matched by tests elsewhere and must read exactly:
  - too short: `payload too short: expected {expected} bytes, got {actual}`
  - wrong start byte: `bad start byte 0x{byte:02x}`
  - checksums: `checksum mismatch`
  - `/i.php` fixed-field check failed: the message contains the word `header`
  - `/t.php` command check failed: the message contains the word `command`
  - unknown path in `parse_upload`: the message contains `not an upload path`

  Check in this order: length, start byte, checksums, then the layout's fixed fields.

## Enums (all `enum.StrEnum`)

`Endpoint`: `IPHP = "/i.php"`, `TPHP = "/t.php"`.

`InverterModel`: `BDM_400 = "BDM-400"`, `BDM_800 = "BDM-800"`, `BDM_1200_LV = "BDM-1200-LV"`, with:

- classmethod `from_name(name: str) -> InverterModel | None`: lenient. Ignore case and every character that is not a
  letter or digit, so `BDM-800`, `bdm800`, `BDM 800` all give `BDM_800`. `BDM1200LV` and `BDM1200` both give
  `BDM_1200_LV`. Anything else, including the empty string and `BDM-600`, gives `None`.
- property `endpoint -> Endpoint`: `TPHP` for the BDM-1200-LV, `IPHP` for the others.
- `scale_power_w(raw: int) -> float` and `scale_energy_wh(raw: int) -> float`: the factors of PROTOCOL.md section 5.

`ErrorState`: `OK = "ok"`, `GRID_LOSS = "grid_loss"`, `ANTI_ISLANDING_SYNC = "anti_islanding_sync"`,
`UNKNOWN = "unknown"`.

`OperatingMode`: `DEEP_SLEEP = "deep_sleep"`, `AWAKE_STANDBY = "awake_standby"`, `ACTIVE_STANDBY = "active_standby"`,
`GENERATING = "generating"`, `UNKNOWN = "unknown"`.

## `Telemetry`

A frozen, slotted, keyword-only dataclass for one decoded frame. Values are **not rounded**.

| Field                | Type                         | Default                              | Content                                                             |
| -------------------- | ---------------------------- | ------------------------------------ | ------------------------------------------------------------------- |
| `endpoint`           | `Endpoint`                   | required                             | Which layout it came from                                           |
| `model`              | `InverterModel`              | required                             | The model whose scales were applied                                 |
| `serial_number`      | `int`                        | required                             |                                                                     |
| `status_code`        | `int`                        | required                             | The raw status word                                                 |
| `ac_power_w`         | `float`                      | required                             |                                                                     |
| `voltage_v`          | `float`                      | required                             | The voltage word, scaled; docstring explains it is not grid voltage |
| `ac_frequency_hz`    | `float`                      | required                             |                                                                     |
| `temperature_c`      | `float`                      | required                             |                                                                     |
| `daily_energy_wh`    | `float`                      | required                             |                                                                     |
| `mode_word`          | `int`                        | required                             | The raw 16-bit mode word                                            |
| `dc_current_ch1_a`   | `float`                      | `0.0`                                | `/i.php` only                                                       |
| `dc_current_ch2_a`   | `float`                      | `0.0`                                | `/i.php` only                                                       |
| `reactive_power_var` | `float`                      | `0.0`                                | `/i.php` only                                                       |
| `pv_input_power_w`   | `tuple[float, float, float]` | `(0.0, 0.0, 0.0)`                    | `/t.php` only                                                       |
| `pv_input_energy_wh` | `tuple[float, float, float]` | `(0.0, 0.0, 0.0)`                    | `/t.php` only                                                       |
| `bdnz_id`            | `int \| None`                | `None`                               | `/t.php` only: offsets 15-18, the site's BDNZ-WIFI device ID        |
| `raw`                | `bytes`                      | required, last, excluded from `repr` | The exact frame decoded: the first 45 or 69 bytes of the payload    |

Properties:

- `dc_current_a -> float`: channel 1 plus channel 2.
- `error_state -> ErrorState`: the status word through PROTOCOL.md section 6.
- `operating_mode -> OperatingMode`: the low byte of the mode word through section 6, model-aware (a BDM-800's
  `0x05` is `GENERATING`). For a `/t.php` frame return whatever the BDM-400 column gives; callers ignore it.
- `serial_hex -> str`: `format_serial(serial_number)`.
- `bdnz_hex -> str | None`: `format_serial(bdnz_id)`, or `None` when `bdnz_id` is `None`.

## Functions

- `format_serial(serial_number: int) -> str`: 8 lowercase hex digits, zero-padded.
- `checksums_valid(frame: bytes) -> bool`: both checksums of PROTOCOL.md section 2 over the whole given bytes;
  `False` for anything shorter than 4 bytes.
- `is_framed(payload: bytes) -> bool`: starts with `START_BYTE` and `checksums_valid(payload)`. Used to decide whether
  a frame of unknown layout is still worth forwarding; must not raise for any input, including empty bytes.
- `parse_iphp(payload: bytes, model: InverterModel) -> Telemetry`: decode `/i.php`. A payload longer than 45 bytes
  is decoded from its first 45 bytes (trailing bytes ignored); `raw` holds those 45.
- `parse_tphp(payload: bytes) -> Telemetry`: decode `/t.php`, always `BDM_1200_LV`. Same rule with 69 bytes.
- `parse_upload(path: str, payload: bytes, iphp_model: InverterModel) -> Telemetry`: `/i.php` → `parse_iphp` with
  `iphp_model`; `/t.php` → `parse_tphp`, ignoring `iphp_model`; any other path raises `ProtocolError`.
- `time_sync_reply(now: datetime) -> str`: `now` formatted as `YYYYMMDDHHMMSS`, using its wall-clock fields as given
  (no timezone conversion).

## Code standards

The project lints with ruff (`select = ["ALL"]` with a few exceptions), line length 120, Google-style docstrings
(with `Returns:` / `Raises:` / `Args:` sections where they apply), and type-checks with pyright. Every public name
and every module needs a docstring. Docstrings should say what is calibrated and what is uncertain, in the terms of
PROTOCOL.md. Tests use pytest; each test module starts with `pytestmark = pytest.mark.unit`, and test functions
have no docstring requirement.
