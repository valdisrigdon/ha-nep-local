---
id: 20261213-clean-room-protocol-decoder
status: accepted
---

# Decode the NEP payloads with a clean-room implementation

## Context

NEP microinverters upload binary telemetry to `www.nepviewer.net`. The format was reverse-engineered in
[nep-local-gw](https://github.com/valdisrigdon/nep-local-gw), a Rust gateway licensed under the GPL-3.0. No Python
library for the format exists. This integration is licensed under the MIT License, so it cannot carry a translation
of nep-local-gw's decoder.

Since Home Assistant 2026.8 a new Home Assistant OS installation serves its own web interface on port 80, the port the
inverter posts to, so receiving the uploads inside Home Assistant is simpler than running the gateway beside it.

## Decision

Write the decoder (`api/protocol.py`) in a clean room: a facts-only protocol specification written from
nep-local-gw's published findings, and an implementation by a separate session that only saw that specification.
The process and its record are in [docs/development/clean-room](../clean-room/README.md).

## Considered options

- **Port nep-local-gw's decoder and license the integration under the GPL-3.0.** Simplest, and done once on another
  branch; it rules out the MIT License for the whole integration.
- **Ask nep-local-gw's contributors to relicense their decoder.** Depends on four people's answers.
- **Publish a Python library first.** The format is small and still changing; every correction would need two
  releases.

## Consequences

- The integration stays MIT-licensed. nep-local-gw is credited for the reverse engineering in the README.
- New protocol facts go into the specification first and into the code from there (see the clean-room README).
- The clean room has one disclosed exposure (tooling loaded nep-local-gw's notes into the implementer's context); a
  stricter repetition is possible without changing anything else in the integration.
