# The clean-room protocol decoder

`custom_components/nep_local/api/protocol.py` decodes the uploads of NEP microinverters. The protocol was
reverse-engineered by the [nep-local-gw](https://github.com/valdisrigdon/nep-local-gw) project, whose code and notes
are licensed under the GPL-3.0. This integration is MIT-licensed, so its decoder was written in a clean room: from a
description of the protocol's facts, by an implementer who never saw nep-local-gw's code or notes.

Copyright protects the expression of a program, not the facts it relies on. Byte offsets, number formats, scale
factors and the meaning of a status value are facts about how the inverter behaves; anyone may implement them.

## The process

1. **Specification.** An author who had read nep-local-gw wrote [PROTOCOL.md](../PROTOCOL.md): the protocol's facts,
   in new words and a new arrangement, with no code and no prose taken from nep-local-gw. Its worked examples are
   either the maintainer's own captures or frames constructed for the document. The same author wrote
   [INTERFACE.md](INTERFACE.md), the Python interface the rest of this integration calls.
2. **Quarantine.** Before the implementation started, every copy of nep-local-gw and of an earlier ported decoder
   was moved out of the workspace the implementer could use.
3. **Implementation.** A separate agent session, started without the specification author's context, received only
   PROTOCOL.md, INTERFACE.md, the lint configuration and the maintainer's own BDM-1200-LV capture. It was
   instructed not to look anywhere else, not to use the web, and to log every file it read and every command it ran:
   [CLEAN_ROOM_LOG.md](CLEAN_ROOM_LOG.md). It wrote the decoder and its tests.
4. **Verification.** Outside the clean room, the specification author compared the new decoder with the earlier
   port on 64,156 inputs — real captures, constructed frames, and random valid, corrupted, truncated and padded
   frames on every path with every model. The decoded values, rejections and error classes agreed on every input;
   only the wording of one error message differed, as the interface allows. The comparison script and the earlier
   port are not part of this repository.

## Known exposure

The implementer's log discloses one exposure it did not cause: the agent tooling loaded the notes file (`CLAUDE.md`)
of a nep-local-gw checkout that was connected to the session into the implementer's context before its first step.
That file describes the BDM-400 and BDM-800 fields and quotes a few lines of Rust. The implementer did not open the
folder and states that nothing in its code came from that text; every constant and offset in `protocol.py` is
traceable to PROTOCOL.md. For a stricter result, repeat step 3 in a session with no nep-local-gw folder connected.

## Changing the decoder

Keep the separation for changes to the protocol's facts: record a new fact in PROTOCOL.md first, with where it came
from (a capture of your own, a meter comparison), then change the code from the document. Do not copy from
nep-local-gw's code or notes.
