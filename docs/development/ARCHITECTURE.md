# Architecture Overview

NEP Local receives the telemetry NEP microinverters upload to the NEP cloud. Nothing is polled: each upload is pushed
by the inverter, decoded, stored, and handed to the entities at once.

## Directory Structure

```text
custom_components/nep_local/
├── __init__.py              # async_setup registers the view; async_setup_entry starts the listener
├── config_flow.py           # Config flow entry point (discovery shim)
├── const.py                 # Option keys and defaults
├── data.py                  # Runtime data: the coordinator and the optional listener
├── diagnostics.py           # Diagnostics, serial numbers masked
├── icons.json               # Icons for the enum and PV input sensors
├── manifest.json            # local_push, depends on http, single config entry
├── api/                     # The protocol; no Home Assistant import
│   ├── protocol.py          # Decoder for /i.php and /t.php, the time-sync reply
│   ├── bdnz.py              # Decoder for the BDNZ-WIFI export limiter's UDP broadcast
│   ├── broadcast_listener.py # UDP listener on port 8900 for that broadcast
│   ├── listener.py          # aiohttp server for when Home Assistant does not serve port 80
│   └── upstream.py          # Raw-TCP relay to the NEP cloud, with the loop guard
├── coordinator/
│   ├── base.py              # Push coordinator: latest reading per serial, relay, availability clock
│   ├── bdnz.py              # BDNZ-WIFI coordinator: every broadcast in, one mean per minute out
│   └── view.py              # POST /i.php and /t.php on Home Assistant's own web server
├── config_flow_handler/
│   ├── config_flow.py       # The user step; answers are stored as options
│   ├── options_flow.py      # The same form after setup; reloads the entry
│   ├── schemas/options.py   # The shared probatio schema
│   └── validators/options.py # Port and address checks
├── entity/base.py           # One inverter, one device; availability from the coordinator
├── entity/bdnz.py           # One BDNZ-WIFI export limiter, one device
├── binary_sensor/__init__.py # The limiter's Online sensor
├── sensor/
│   ├── __init__.py          # Adds sensors per inverter, from the device registry and as new serials appear
│   ├── bdnz.py              # The limiter's Export limit sensor
│   ├── descriptions.py      # Sensor descriptions per upload format
│   └── entity.py            # The sensor entity
└── translations/en.json
```

## Data Flow

```text
inverter ──POST /t.php──▶ Home Assistant's web server (view.py)  ─┐
         ──POST /i.php──▶ or the integration's listener           ├─▶ coordinator.async_handle_upload(path, body)
                                                                  ─┘        │
                ┌──────────────────────────────────────────────────────────┼──────────────────────┐
                ▼                                                           ▼                      ▼
        relay to the cloud (background task,              parse_upload → data[serial] =     reply: local time
        only framed messages, only when enabled)          InverterReading(telemetry, now)   YYYYMMDDHHMMSS
                                                                            │
                                                                            ▼
                                                   sensors of that serial; a new serial adds a device
```

Every minute the coordinator hands its data out again, unchanged, so each entity re-checks whether its inverter's
latest reading is still current. Once it is not, each sensor shows what its description's `WhenQuiet` rule says:
power reads 0, the energy counters keep the day's total until local midnight, the other readings go unavailable.

## Core Components

### Protocol (`api/protocol.py`)

A pure decoder: bytes in, a frozen `Telemetry` dataclass out, or `ProtocolError`. It validates the start byte, the
fixed header and both checksums, and applies the per-model scales. Field docstrings record what is calibrated and
what is uncertain. It was written in a clean room from [the protocol specification](PROTOCOL.md);
changes to the protocol's facts go into that document first. Nothing in `api/` imports Home Assistant, so the
decoder is tested with plain bytes.

### Receiving

The inverter posts to port 80, so the uploads arrive in one of two places, both ending in the same coordinator method:

- `coordinator/view.py` registers `/i.php` and `/t.php` on Home Assistant's own web server, once in `async_setup`,
  since a view cannot be removed again. It looks the loaded entry up per request and answers 503 while there is none.
- `api/listener.py` is an aiohttp server on a port of its own, started and stopped with the config entry.

### Coordinator (`coordinator/base.py`)

A `DataUpdateCoordinator[dict[str, InverterReading]]` keyed by the serial number in hexadecimal. Uploads arrive
through `async_handle_upload`, which calls `async_set_updated_data`; the one-minute update interval only re-evaluates
availability. The relay runs as a config-entry background task, so the inverter's reply never waits for the cloud; its
failures are logged once per outage, and a loop raises the `upstream_loop` repair issue.

### Entities

Inverters are not configured: a device appears with an inverter's first upload. At startup the sensor platform
recreates the sensors of every device the entry already has, so history continues across restarts. Unique IDs are
`<serial>_<key>`.

A BDM-1200-LV names its site's BDNZ-WIFI export limiter in every upload (`Telemetry.bdnz_id`). Once a device with the
identifier `bdnz_<id>` (`entity.bdnz_identifier`) exists in the same entry, the inverter's device is shown as
connected via it; the sensor platform checks on every coordinator update, so the order in which the two devices
appear does not matter, and the device registry keeps the link from then on.

With the BDNZ-WIFI option on, `api/broadcast_listener.py` holds UDP port 8900 and hands every datagram to the
`BdnzCoordinator`, which decodes it and collects the control value per limiter. Its one-minute update publishes each
limiter's mean, rounded to the value's step of 4, and whether it broadcast within the last 10 seconds; a limiter's
first broadcast is published at once, so its device appears without delay. Updating the entities per broadcast would
write about 8,000 states a day; once a minute it is about 1,000.

## AI Agent Context

Agent-facing content is layered so each piece is loaded only when it is relevant:

| Layer                             | Loaded                      | Contains                                          |
| --------------------------------- | --------------------------- | ------------------------------------------------- |
| `AGENTS.md`                       | always                      | project identity, workflow rules, validation loop |
| `.agents/instructions/*.md`       | per touched file            | passive style rules for one file type             |
| `.agents/skills/*/SKILL.md`       | when a task matches         | active procedures for a specific kind of work     |
| `docs/development/`, `docs/user/` | when a human or agent reads | explanations, decisions, guides — this document   |

Style rules belong in `.agents/instructions/`, procedures belong in a skill, explanations belong in `docs/`.

One copy of each instruction file serves two agents: GitHub Copilot and VS Code match its `applyTo` glob string,
Claude Code matches the same patterns via `paths` (a YAML list, one pattern per item) and reaches the same files
through the `.claude/rules/instructions` symlink. Codex and OpenCode have no comparable file-triggered mechanism —
their nested `AGENTS.md` support keys off the working directory or the files read, not on file-type patterns — so
they rely on the root `AGENTS.md` plus the pointers each skill carries.

The skill catalogue, the symlink layout that makes one directory work for every agent vendor, and the rules for writing
a new skill are documented in [`.agents/skills/README.md`](../../.agents/skills/README.md).

For working with AI coding agents in this repository, see [`AI_AGENTS.md`](./AI_AGENTS.md).

## Key Design Decisions

Architectural and design decisions made during development are records in [decisions/](decisions/README.md).

## Testing Strategy

- `tests/api/`: the decoder against the specification's worked examples, a 40-upload live capture and seeded random
  frames from an independent frame builder; the listener
  and the relay over real TCP connections on 127.0.0.1
- `tests/coordinator/`, `tests/sensor/`, `tests/test_*.py`: the integration through Home Assistant — uploads posted to
  the real view with `hass_client_no_auth`, states and registries asserted, the relay mocked at
  `UpstreamRelay.async_relay`, entities and diagnostics snapshotted
- Recorded uploads are in `tests/fixtures/`, with serial numbers anonymized and checksums recomputed

## Dependencies

No PyPI requirements: the decoder is the integration's own, see
[the decision record](decisions/20261213-clean-room-protocol-decoder.md). Home Assistant's `http` component is a dependency.
