# NEP microinverter and gateway protocol

A description of the binary telemetry that NEP microinverters send to the NEP cloud (sections 1–7), and of the
traffic of NEP's BDNZ-WIFI monitoring and export-limiting gateway (section 8), written so that a decoder can be built
from it alone. It states observed facts about the devices' behaviour — byte positions, number formats, scale
factors, value meanings — and how confident each one is. It contains no program code.

Sources of the facts in sections 1–7: packet captures of real inverters, comparison of decoded values against an
independent energy meter, and against the NEP cloud's own displayed values. These measurements were published by the
nep-local-gw project, whose contributors did the reverse engineering. Section 8 and the notes that point to it come
from the maintainer's own captures and measurements, listed in section 8.

## 1. Transport

- The inverter resolves `www.nepviewer.net` and sends an HTTP/1.1 `POST` to port 80, unencrypted.
- The request carries only three headers: `Host: www.nepviewer.net`, `Connection: close`, and `Content-Length`.
- The body is one binary frame (section 2). There is no other encoding: no form fields, no base64.
- Two paths exist, each with its own frame layout:
  - `/i.php`: 45-byte frames, sent by the BDM-400 and BDM-800 about every 10 minutes.
  - `/t.php`: 69-byte frames, sent by the BDM-1200-LV about every 5 minutes (297 s observed).
- The cloud answers `200 OK` with a body of 14 ASCII digits: the current local wall-clock time as
  year, month, day, hour, minute, second, each zero-padded (`YYYYMMDDHHMMSS`, e.g. 9:04:27 am on
  11 December 2026 is `20261211090427`). The inverter sets its clock from this reply. It is the same for both paths.
- Inverters stop sending at night and resume in the morning.

## 2. Framing (both layouts)

All multi-byte numbers are **little-endian** (least significant byte first). Offsets count from 0.

| Offset         | Size | Content                                                                         |
| -------------- | ---- | ------------------------------------------------------------------------------- |
| 0              | 1    | Start byte, always `0x79`                                                       |
| 1              | 2    | A length-like word. `/i.php`: always 38 (`26 00`). `/t.php`: 62 (`3e 00`) seen. |
| 3              | 2    | Command bytes, always `40 14` (these two bytes in this order)                   |
| last two bytes | 2    | Checksums (below)                                                               |

In every frame described in this document, from the inverters and from the BDNZ gateway, the length-like word at offset 1 equals the
frame's total length minus 7. The BDNZ gateway uses the same framing and checksums with other command bytes
(section 8.3).

**Checksums.** Take every byte strictly between the start byte and the two checksum bytes: offset 1 up to and
including offset `length − 3`. The second-to-last byte of the frame is the arithmetic sum of those bytes, modulo 256.
The last byte is the bitwise exclusive-or of those same bytes. A frame is intact only when both match.

The checksums are the integrity guarantee. Several header fields that look like constants are not constant across
models and situations (see `/i.php` offsets 5–12 and 15–18), so a decoder should not reject a frame for their values.

## 3. Shared fields

These positions mean the same thing in both layouts:

| Offset | Size | Type     | Meaning                                                                         |
| ------ | ---- | -------- | ------------------------------------------------------------------------------- |
| 19     | 4    | unsigned | Serial number of the inverter. Shown as 8 lowercase hex digits, e.g. `deadbeef` |
| 23     | 2    | unsigned | Status word (section 6)                                                         |
| 25     | 2    | unsigned | AC output power, raw; scale depends on the model (section 5)                    |
| 33     | 2    | unsigned | Grid frequency: raw ÷ 256 = Hz                                                  |
| 35     | 2    | unsigned | Internal (DSP) temperature: raw ÷ 100 = °C                                      |
| 37     | 2    | unsigned | Energy produced today, raw counter; scale depends on the model (section 5)      |
| 39     | 2    | unsigned | Mode word (section 6)                                                           |

Notes:

- The frequency is counted against the inverter's own oscillator and can read a few tenths of a percent low. The ÷256
  scale itself is correct.
- The energy counter resets once a day, in the morning when the inverter wakes, not at midnight. Within a day it only
  increases. After the inverter loses DC power completely it can come back with an older, lower value.

## 4. Layouts

### 4.1 `/i.php` — 45 bytes (BDM-400, BDM-800)

| Offset | Size | Type     | Meaning                                                                                             |
| ------ | ---- | -------- | --------------------------------------------------------------------------------------------------- |
| 0–4    |      |          | Framing (section 2); offset 1–2 is 38                                                               |
| 5      | 8    |          | Gateway field, no telemetry. BDM-400: `ff ff ff ff ff ff ff ff`. BDM-800: `00 00 0f 0f 0f 0f 00 00` |
| 13     | 2    | unsigned | Always 28 (`1c 00`)                                                                                 |
| 15     | 4    |          | Marker, no telemetry. Usually `c3 c3 c3 c3`; `ff ff ff ff` seen for a long time after a reset       |
| 19–26  |      |          | Shared fields (serial, status, AC power)                                                            |
| 27     | 2    | unsigned | Voltage word: raw ÷ 25.6 = volts (see 4.3)                                                          |
| 29     | 2    |          | Unknown                                                                                             |
| 31     | 1    | unsigned | DC current, channel 1: raw ÷ 10 = amperes                                                           |
| 32     | 1    | unsigned | DC current, channel 2: raw ÷ 10 = amperes                                                           |
| 33–40  |      |          | Shared fields (frequency, temperature, energy, mode word)                                           |
| 41     | 2    | signed   | A reading labelled reactive power: two's-complement 16-bit, raw ÷ 100 = var (see 4.3)               |
| 43     | 2    |          | Checksums                                                                                           |

A frame is a valid `/i.php` frame when it is 45 bytes, starts with `0x79`, both checksums match, offsets 1–2 hold 38,
offsets 3–4 hold `40 14`, and offsets 13–14 hold 28. Offsets 5–12 and 15–18 must **not** be checked.

The two DC current bytes: the BDM-400 has one PV input and always reports 0 in byte 31; its current is in byte 32. The
BDM-800 has two inputs (two MPPT channels) and fills both bytes. Reading bytes 31–32 as one 16-bit number is wrong
(it gives impossible currents near 1000 A on the BDM-800). The total DC current, the sum of the two, is reliable;
which byte belongs to which physical input has been inferred from very little data and is unconfirmed.

### 4.2 `/t.php` — 69 bytes (BDM-1200-LV)

The BDM-1200-LV has three PV inputs. After the shared fields come three 6-byte groups, one per input, starting at
offsets 43, 49 and 55. Within a group, the first two bytes are that input's AC power and the next two its energy
counter for today; the last two bytes of a group have different meanings (below).

| Offset | Size | Type     | Meaning                                                            |
| ------ | ---- | -------- | ------------------------------------------------------------------ |
| 0–4    |      |          | Framing (section 2); offset 1–2 seen as 62                         |
| 5      | 8    |          | `ff` × 8 seen; no telemetry                                        |
| 13     | 2    |          | 52 (`34 00`) seen                                                  |
| 15     | 4    | unsigned | ID of the site's BDNZ gateway (see below the table)                |
| 19–26  |      |          | Shared fields (serial, status, AC power — the total of all inputs) |
| 27     | 2    |          | Unknown (seen equal to offsets 41–42)                              |
| 29     | 4    |          | Unknown                                                            |
| 33–40  |      |          | Shared fields (frequency, temperature, total energy, mode word)    |
| 41     | 2    |          | Unknown                                                            |
| 43     | 2    | unsigned | Input 1 AC power, raw (power scale)                                |
| 45     | 2    | unsigned | Input 1 energy today, raw (energy scale)                           |
| 47     | 2    |          | Unknown                                                            |
| 49     | 2    | unsigned | Input 2 AC power, raw                                              |
| 51     | 2    | unsigned | Input 2 energy today, raw                                          |
| 53     | 2    | unsigned | Voltage word: raw ÷ 51.2 = volts (see 4.3)                         |
| 55     | 2    | unsigned | Input 3 AC power, raw                                              |
| 57     | 2    | unsigned | Input 3 energy today, raw                                          |
| 59     | 6    |          | Zero in every capture                                              |
| 65     | 2    |          | Unknown; varies                                                    |
| 67     | 2    |          | Checksums                                                          |

A frame is a valid `/t.php` frame when it is 69 bytes, starts with `0x79`, both checksums match, and offsets 3–4 hold
`40 14`. Offsets 1–2 and 13–14 have only been seen from one inverter and are not checked.

Relations that hold in every capture: the three input powers add up to the total AC power (to within 0.1 W after
scaling); the three input energies add up to the total energy to within two counts; every counter only increases
within a day. The BDM-1200-LV `/t.php` layout has no DC current or reactive power fields.

Offsets 15–18 were earlier recorded as varying with no known meaning. In all 41 frames of the maintainer's capture
they hold the device ID of the BDNZ gateway installed at the same site (section 8.2), in the same little-endian form
the gateway uses. Whether they change when an inverter has no gateway, or is moved to another, has not been observed.

### 4.3 Values whose meaning is uncertain

- **Voltage word** (`/i.php` 27–28, `/t.php` 53–54). Not the grid's RMS voltage on the BDM-800 or BDM-1200-LV. On
  the BDM-800, measured against a meter: at near-zero output it rests near half the grid's peak voltage; while
  generating it falls as output rises, matching grid voltage only around 400–550 W. On the BDM-1200-LV it varies with
  which input is active. On the BDM-400 it was originally read as grid voltage but never checked against a meter.
- **Reactive power** (`/i.php` 41–42). Behaves unlike reactive power: it reports large values when the output relay
  is open, and its unsigned reading rises steadily with output power. Treat as an unexplained diagnostic.
- **DC channel order** (`/i.php` 31 and 32): see 4.1.

## 5. Scales by model

The frame does not say which model sent it, except that only the BDM-1200-LV uses `/t.php`. The BDM-400 and BDM-800
send `/i.php` frames of identical layout, but their power and energy fields need different factors, so the decoder is
told the model for `/i.php`.

| Model       | Path     | AC power (offset 25, and per input) | Energy (offset 37, and per input) | Confidence                                              |
| ----------- | -------- | ----------------------------------- | --------------------------------- | ------------------------------------------------------- |
| BDM-400     | `/i.php` | raw ÷ 100 W                         | raw × 0.2 Wh                      | as originally documented; never checked against a meter |
| BDM-800     | `/i.php` | raw ÷ (25 × π) W                    | raw × 0.2308 Wh                   | both fitted against a reference meter over three days   |
| BDM-1200-LV | `/t.php` | raw ÷ 25.6 W                        | raw × 3.4 Wh                      | power matches the cloud; energy is provisional (below)  |

- **BDM-800 power.** With the BDM-400 factor the BDM-800 read low by a constant ratio of 1.273 from 20 W to 620 W,
  which equals 4/π to measurement precision; ÷(25π) ≈ ÷78.54 removes it. Use π exactly, not 78.54.
- **BDM-800 energy.** 0.2308 Wh per count (≈ 3/13), fitted over clean counter segments; use 0.2308 exactly.
- **BDM-1200-LV energy.** 3.4 Wh per count was fitted by integrating AC power over a 3-hour, 40-upload capture
  (632 Wh over 186 counts; each input's own counter agreed at 3.39–3.42). Five-minute sampling only pins it to a few
  percent. It should be presented as provisional.

## 6. Status word and mode word

**Status word** (offset 23), the grid condition:

| Value    | Meaning                                       |
| -------- | --------------------------------------------- |
| `0x0000` | Normal                                        |
| `0x0020` | Grid lost                                     |
| `0x0004` | Re-synchronising to the grid (anti-islanding) |
| other    | Unknown                                       |

**Mode word** (offset 39). Only its **low byte** (offset 39 itself) has known meaning, and only on the `/i.php`
models; the high byte is not understood.

| Low byte | BDM-400                                   | BDM-800                                                                |
| -------- | ----------------------------------------- | ---------------------------------------------------------------------- |
| `0x01`   | Deep sleep                                | Deep sleep                                                             |
| `0x04`   | Awake, standby                            | Awake, standby                                                         |
| `0x05`   | Active standby (seen during a grid event) | **Generating** — it reports 0x05 all day while producing at full power |
| `0x06`   | Generating                                | Generating                                                             |
| other    | Unknown                                   | Unknown                                                                |

On the BDM-1200-LV the mode word is not decoded (it was `05 ec` in every capture).

## 7. Worked examples

### 7.1 A real BDM-1200-LV `/t.php` frame

The first upload of the 40-upload capture (serial replaced by `0xdeadbeef`, the gateway ID at offsets 15–18 by
`0xfeedface`, checksums recomputed):

```text
793e004014ffffffffffffffff3400cefaedfeefbeadde0000ee09891b200800011a3cff0a130005ec891b3c0306009a
1b61030600581b500306000000000000009c89c963
```

(one line; wrapped here). Decoded:

| Field          | Bytes         | Raw    | Value                          |
| -------------- | ------------- | ------ | ------------------------------ |
| Gateway ID     | `ce fa ed fe` |        | `feedface` (section 8.2)       |
| Serial         | `ef be ad de` |        | `deadbeef` (3735928559)        |
| Status         | `00 00`       | 0      | normal                         |
| AC power       | `ee 09`       | 2542   | 2542 ÷ 25.6 = 99.296875 W      |
| Frequency      | `1a 3c`       | 15386  | 60.1015625 Hz                  |
| Temperature    | `ff 0a`       | 2815   | 28.15 °C                       |
| Energy today   | `13 00`       | 19     | 19 × 3.4 = 64.6 Wh             |
| Mode word      | `05 ec`       | 0xec05 | not decoded                    |
| Input 1 power  | `3c 03`       | 828    | 32.34375 W                     |
| Input 1 energy | `06 00`       | 6      | 20.4 Wh                        |
| Input 2 power  | `61 03`       | 865    | 33.7890625 W                   |
| Input 2 energy | `06 00`       | 6      | 20.4 Wh                        |
| Voltage word   | `58 1b`       | 7000   | 7000 ÷ 51.2 = 136.71875 V      |
| Input 3 power  | `50 03`       | 848    | 33.125 W                       |
| Input 3 energy | `06 00`       | 6      | 20.4 Wh                        |
| Checksums      | `c9 63`       |        | sum mod 256 = 0xc9, XOR = 0x63 |

The last upload of the capture reports 499.296875 W, inputs 164.296875 / 168.2421875 / 166.6796875 W, energy
205 counts = 697.0 Wh, inputs 67 / 69 / 68 counts.

### 7.2 A constructed BDM-400 `/i.php` frame

Built for this document, not captured:

```text
7926004014ffffffffffffffff1c00c3c3c3c3785634120000204e00180000001e003c7210dc05060038ff2e48
```

Serial `12345678`; status 0; power raw 20000 → 200.0 W (as BDM-400); voltage word 6144 → 240.0 V; DC channel 1 = 0,
channel 2 = 30 → 3.0 A, total 3.0 A; frequency 15360 → 60.0 Hz; temperature 4210 → 42.1 °C; energy 1500 → 300.0 Wh;
mode word 0x0006 → generating; reactive reading `38 ff` = −200 → −2.0 var.

Decoded with BDM-800 scales instead, the same frame gives 20000 ÷ (25π) = 254.6479 W and 1500 × 0.2308 = 346.2 Wh.

### 7.3 A constructed BDM-800 `/i.php` frame

```text
792600401400000f0f0f0f00001c00c3c3c3c30df0feca0000307500170000262a00328813a00f050018fc441e
```

Gateway field `00 00 0f 0f 0f 0f 00 00`; serial `cafef00d`; power raw 30000 → 381.9719 W; voltage word 5888 →
230.0 V; channel 1 = 38 → 3.8 A, channel 2 = 42 → 4.2 A, total 8.0 A; frequency 12800 → 50.0 Hz; temperature
5000 → 50.0 °C; energy 4000 → 923.2 Wh; mode low byte 0x05 → generating on a BDM-800; reactive `18 fc` = −1000 →
−10.0 var.

## 8. BDNZ-WIFI gateway

NEP's BDNZ-WIFI-2 is a Wi-Fi gateway sold with NEP microinverters for monitoring and export limiting. It measures the
household's supply with its own current clamps and has two outputs:

- an MQTT connection to the NEP cloud, carrying a meter report every 5 minutes (8.4, 8.5) and, from the cloud, report
  requests and the export-control setting (8.8), and
- a UDP broadcast on the local network about every 1.8 seconds, carrying one control value for the inverters (8.6).

**Sources.** One gateway at one site: a North American 120/240 V split-phase service with one BDM-1200-LV.
Captures taken by the maintainer on 14 and 15 December 2026:

- 2 h 24 min at the router (14 December, 14:07–16:31), with the inverter at 0–35 W and sunset during the capture;
- 10 minutes at the router across a gateway power-cycle and a load test (oven and kettle on, then off);
- 26 minutes at the gateway's Wi-Fi access point, with an oven on for 6 minutes and a hair dryer for 2 minutes;
- two captures of 2–3 minutes at the access point on 16 December, while the export-control setting was changed in the
  NEP app: off, on at 500 W, 2,000 W and 0 W; then on at 500 W, off, and on at 0 W, opening the gateway's page in
  the app between changes.

Decoded values were compared with a Sense whole-home energy monitor (5-minute mean, minimum and maximum of household
power and of each leg's voltage) and with the inverter's own uploads. The inverter's UDP ports were probed once.
In total: 6,813 broadcasts, 15 meter reports and 9 export-control settings.

### 8.1 Capture notes

These are observations about capturing, not about the protocol:

- At the site's router (a UniFi Cloud Gateway Max), a capture stops showing the MQTT connection within a few
  minutes, while the broadcasts keep appearing. The connection stays up the whole time: the same TCP connection
  was seen again 21 hours later, and a capture at the access point showed it carrying keep-alives without a gap. The
  cause is not confirmed; the router probably moves established connections to a path that bypasses packet capture.
  Capturing at the gateway's Wi-Fi access point shows every packet.
- At the access point, each broadcast was captured twice. The copies are identical.

### 8.2 Identity

- **Device ID.** A 32-bit number. Printed as 8 uppercase hex digits in the MQTT topics and in the gateway's DHCP host
  name (`MI-` followed by the ID). Inside frames it is stored little-endian, like the inverter serial. Examples in this
  section use `0xFEEDFACE` (bytes `ce fa ed fe`) in place of the real ID.
- **MQTT client ID.** The gateway's Wi-Fi MAC address as 12 uppercase hex digits without separators.
- **Product string.** The topics contain `BDNZ-WIFI-3` although the unit is sold as BDNZ-WIFI-2. Not checked on
  other units.
- **Link to the inverter.** The BDM-1200-LV's own upload carries this ID at offsets 15–18 (section 4.2).

### 8.3 Framing and commands

Every gateway frame uses the framing and both checksums of section 2: start byte `0x79`, a little-endian length word
at offset 1 equal to the total length minus 7, two command bytes at offsets 3–4, and the sum and exclusive-or
checksums in the last two bytes. Both checksums matched in every gateway and cloud frame captured.

| Command bytes | Sender  | Length | Content                                        |
| ------------- | ------- | ------ | ---------------------------------------------- |
| `00 20`       | cloud   | 15     | Request for a meter report (8.4)               |
| `00 20`       | gateway | 50     | Meter report on request (8.5)                  |
| `00 21`       | cloud   | 23     | Export-control setting (8.8)                   |
| `00 21`       | gateway | 16     | Acknowledgement of a setting                   |
| `00 22`       | gateway | 50     | Meter report (8.5)                             |
| `00 22`       | cloud   | 15     | Acknowledgement of a meter report              |
| `00 55`       | gateway | 27     | Device information, sent once after connecting |
| `00 55`       | cloud   | 16     | Acknowledgement of the device information      |
| `40 15`       | gateway | 30     | Broadcast to the local network (8.6)           |

In the MQTT frames, offsets 5–8 and 9–12 hold two device addresses: from the gateway, `ff ff ff ff` then the device
ID; from the cloud, the device ID then `ff ff ff ff`. Reading them as destination and source fits every frame but is
an interpretation.

The cloud's acknowledgement of a meter report and its request for one carry nothing after the addresses. Its
acknowledgement of the device information, and the gateway's acknowledgement of a setting, carry one byte, `01`,
which reads as "accepted" but is unconfirmed. The device-information frame carries 12 bytes after the addresses,
`01 d0 07 55 64 00 01 08 02 02 01 01` in the only one captured. Several of them match the meter report's settings
fields (8.5): `d0 07` (2000), `55`, `64 00` (the export limit word, 100, while the setting was 0 W) and `02` (export
control on). That reading is plausible but unconfirmed, as only one such frame was captured.

### 8.4 Transport: MQTT to the cloud

- The gateway resolves `broker.nepviewer.net` (the only name it looks up) and connects to TCP port 1883 with plain,
  unencrypted MQTT. During the captures the name resolved to `3.71.71.135`.
- CONNECT: protocol MQTT 3.1.1 (level 4), clean session, keep-alive 60 seconds, the user name and password flags both
  set, and both values empty strings.
- It subscribes at QoS 1 to `MQTT/DOWNLOAD/BDNZ-WIFI-3/<ID>` and publishes at QoS 1 to
  `MQTT/UPLOAD/BDNZ-WIFI-3/<ID>`.
- Every publish payload is exactly one frame (8.3), with no other encoding.
- It keeps one connection open for days and sends PINGREQ every 60 seconds. It looked up the broker's name only 5
  times in 9 days, which fits looking it up only when it reconnects.
- After connecting it publishes the device information, then the first meter report about 20 seconds later, then a
  meter report about every 5 minutes. Four consecutive intervals measured 299.4–299.6 seconds, so the report time
  drifts slowly earlier.
- The cloud answers each publish with a PUBACK and, within about one second, an acknowledgement frame on the download
  topic, which the gateway in turn acknowledges with a PUBACK.
- When the gateway's page is opened in the NEP app, the cloud sends a report request (`00 20`). The gateway answers
  within about one second with a meter report tagged `00 20` instead of `00 22`, in the same layout; the cloud sends no
  acknowledgement frame for it. One request of six went unanswered; the next one, 11 seconds later, was answered.
- When the export-control setting is changed in the app, the cloud sends it at once (`00 21`, section 8.8), and the
  gateway acknowledges it within about one second.

### 8.5 Meter report — 50 bytes, command `00 22` (or `00 20` on request)

All multi-byte numbers are little-endian. Each report is a single reading taken when it is sent, not an average over
the 5 minutes: a hair dryer that ran from 12:11 to 12:13 does not appear in the report at 12:13:52.

| Offset | Size | Type     | Meaning                                                   | Confidence |
| ------ | ---- | -------- | --------------------------------------------------------- | ---------- |
| 0–4    |      |          | Framing; length word 43, command `00 22`                  |            |
| 5      | 4    |          | `ff ff ff ff`                                             |            |
| 9      | 4    | unsigned | Device ID                                                 | certain    |
| 13     | 1    |          | Always `01`                                               |            |
| 14     | 2    | unsigned | Always 2000 (`d0 07`), also with export control off (8.8) |            |
| 16     | 2    | see note | Leg 1 (L1) active power, watts                            | confirmed  |
| 18     | 1    | unsigned | L1 voltage, whole volts                                   | good       |
| 19     | 1    |          | Always `00`                                               |            |
| 20     | 1    |          | Always `55` (85); unknown                                 |            |
| 21     | 2    | see note | Leg 2 (L2) active power, watts                            | confirmed  |
| 23     | 1    | unsigned | L2 voltage, whole volts                                   | good       |
| 24     | 2    | see note | Total active power, watts; equals L1 + L2 to within 1 W   | confirmed  |
| 26     | 2    | unsigned | Slowly rising counter (below); unknown                    |            |
| 28     | 2    |          | Always zero                                               |            |
| 30     | 2    | unsigned | Probably L1 current: raw ÷ 100 = amperes                  | probable   |
| 32     | 2    | unsigned | Probably L2 current: raw ÷ 100 = amperes                  | probable   |
| 34     | 2    | unsigned | Stored export limit + 100, watts (8.8)                    | confirmed  |
| 36     | 5    |          | Always zero                                               |            |
| 41     | 2    | unsigned | Grid frequency: raw ÷ 100 = Hz                            | good       |
| 43     | 1    |          | Always 100 (`64`)                                         |            |
| 44     | 1    | unsigned | Export-control mode: 1 off, 2 on (8.8)                    | confirmed  |
| 45     | 3    |          | Always `02 01 01`                                         |            |
| 48     | 2    |          | Checksums                                                 |            |

**Power.** Total power agreed with the reference meter at steady load, reading at or slightly below it (1,812 W
against a 5-minute mean of 1,830 W and a range of 1,791–1,876 W; 1,458 W against a range of 1,470–1,713 W), and rose to 3,860 W and 3,560 W while an oven was on (the
reference peaked at 4,284 W and 4,535 W in those 5-minute slots). The oven, a 240 V load, added about 1,090 W to L1
and 955 W to L2, as a load across both legs should. Only positive values have been seen: whether these fields go
negative, and how, while the site exports power has not been captured. The type of offsets 16, 21 and 24 is
therefore open between unsigned and signed 16-bit.

**Voltage and frequency.** The voltage bytes read 117–121 V, each within about 1 V of the reference meter's range
for that leg in the same 5 minutes; whether the gateway rounds or truncates to whole volts is unknown. The frequency
read 59.97–60.02 Hz; the inverter reported 60.02–60.18 Hz over the same periods.

**Current (offsets 30 and 32).** In every report, voltage × (raw ÷ 100) is greater than or equal to the same leg's
active power, as current must be, giving power factors from 0.59 at light load to 0.95 with the oven on. The two
fields are below the active power in raw units under heavy load, which rules out apparent power in volt-amperes.
Not checked against a clamp meter.

**Counter (offset 26).** 3,163 on 14 December at 14:11, 3,192 on 15 December at 11:23, 3,194 at 12:03, 3,251 on
16 December at 08:55. It rose by 1.4–2.7 per hour, far too slowly to be household energy in any plausible unit.
Unknown.

**Settings (offsets 14, 34 and 44).** Offset 34 read 100 in every report while the setting was 0 W, 600 after it was
set to 500 W, and still 600 after export control was turned off; offset 44 changed from 2 to 1 when it was turned
off. Offset 14 read 2000 throughout, even with export control off. Section 8.8 has the setting command.

### 8.6 Local broadcast — 30 bytes, command `40 15`

- Sent from UDP port 8900 to the local network's broadcast address on port 8900, about every 1.79 seconds, also after
  sunset, and independently of the MQTT connection.
- The BDM-1200-LV has a socket open on UDP port 8900: probed once, it answered neighbouring closed ports with ICMP
  port-unreachable but gave no answer on 8900. It sent nothing to the gateway in the 26-minute access-point capture.

| Offset | Size | Type     | Meaning                                                        |
| ------ | ---- | -------- | -------------------------------------------------------------- |
| 0–4    |      |          | Framing; length word 23, command `40 15`                       |
| 5      | 3    |          | Always `00 00 00`                                              |
| 8      | 4    |          | Always `aa aa aa aa`                                           |
| 12     | 2    |          | Always `00 00`                                                 |
| 14     | 2    |          | Always `16 00`                                                 |
| 16     | 4    |          | Always `aa aa aa aa`                                           |
| 20     | 4    | unsigned | Device ID                                                      |
| 24     | 2    | unsigned | Control value (below)                                          |
| 26     | 2    | unsigned | Always the control value plus 22,845 (`0x593d`), modulo 65,536 |
| 28     | 2    |          | Checksums                                                      |

The relation at offset 26 held in all 6,813 broadcasts; offset 26 carries no information of its own.

**The control value.** Every value seen lies between 1,344 and 1,600 and is a multiple of 4, with 1,600 as a hard
ceiling. It follows household load within seconds, but compressed: about 170 counts for 1,000 W of load, so it is not
watts. Compared with the reference meter in 5-minute slots:

| Household load | Control value (5-minute mean)                     |
| -------------- | ------------------------------------------------- |
| 1,124 W        | 1,429                                             |
| 1,489 W        | 1,500                                             |
| 1,670 W        | 1,531                                             |
| 1,881 W        | 1,575                                             |
| 2,169–2,222 W  | 1,595–1,597 (at the ceiling 90% of the time)      |
| up to 5,642 W  | 1,596–1,600 for as long as an oven and kettle ran |

It is probably the output limit the gateway sends the inverters, rising with household demand up to a maximum.
**This is an interpretation, not confirmed:** in every capture the inverter produced far less than any plausible
limit (0–35 W), so no throttling could be seen. Confirming it needs a capture while solar production exceeds
household load. The unit and the meaning of the ceiling are unknown.

### 8.7 Worked examples

Real frames with the device ID replaced by `0xFEEDFACE` and both checksums recomputed.

Meter report, 15 December 2026 at 12:03:53, oven on:

```text
792b000022ffffffffcefaedfe01d007fa087600551a0676140f7a0c00001e08c305640000000000006e1764020201012187
```

| Field       | Bytes         | Raw  | Value                          |
| ----------- | ------------- | ---- | ------------------------------ |
| Command     | `00 22`       |      | meter report                   |
| Device ID   | `ce fa ed fe` |      | `FEEDFACE`                     |
| L1 power    | `fa 08`       | 2298 | 2,298 W                        |
| L1 voltage  | `76`          | 118  | 118 V                          |
| L2 power    | `1a 06`       | 1562 | 1,562 W                        |
| L2 voltage  | `76`          | 118  | 118 V                          |
| Total power | `14 0f`       | 3860 | 3,860 W                        |
| Counter     | `7a 0c`       | 3194 | unknown                        |
| L1 current  | `1e 08`       | 2078 | 20.78 A (probable)             |
| L2 current  | `c3 05`       | 1475 | 14.75 A (probable)             |
| Frequency   | `6e 17`       | 5998 | 59.98 Hz                       |
| Checksums   | `21 87`       |      | sum mod 256 = 0x21, XOR = 0x87 |

The cloud's acknowledgement of a meter report:

```text
7908000022cefaedfeffffffffd90d
```

Device information after connecting, and its acknowledgement:

```text
7914000055ffffffffcefaedfe01d007556400010802020101b888
7909000055cefaedfeffffffff010e7a
```

Two consecutive broadcasts at 12:05, oven on: control value `3c 06` = 1,596, then `40 06` = 1,600.

```text
7917004015000000aaaaaaaa00001600aaaaaaaacefaedfe3c06795f9f6f
7917004015000000aaaaaaaa00001600aaaaaaaacefaedfe40067d5fa717
```

### 8.8 Export-control setting — 23 bytes, command `00 21`

The NEP app's export-control setting (off, or on with a limit in watts) reaches the gateway as one frame from the
cloud, sent the moment the setting is saved. Offsets 5–8 hold the device ID and 9–12 `ff ff ff ff`, as in every
frame from the cloud (8.3). The 8 bytes of data:

| Offset | Size | Type     | Meaning                                                             |
| ------ | ---- | -------- | ------------------------------------------------------------------- |
| 13     | 2    | unsigned | 2000 when turning export control on, 0 when turning it off; unknown |
| 15     | 1    |          | Always `01`                                                         |
| 16     | 2    | unsigned | Export limit + 100, watts; `ff ff` when turning export control off  |
| 18     | 1    |          | Always `00`                                                         |
| 19     | 1    | unsigned | Mode: 1 off, 2 on                                                   |
| 20     | 1    |          | Always `00`                                                         |
| 21     | 2    |          | Checksums                                                           |

Every setting made in the app, with what was sent:

| Setting in the app | Data bytes                | Offset 16 | Mode |
| ------------------ | ------------------------- | --------- | ---- |
| Off                | `00 00 01 ff ff 00 01 00` | `ffff`    | 1    |
| On, 0 W            | `d0 07 01 64 00 00 02 00` | 100       | 2    |
| On, 500 W          | `d0 07 01 58 02 00 02 00` | 600       | 2    |
| On, 2,000 W        | `d0 07 01 34 08 00 02 00` | 2,100     | 2    |

- **The limit is sent as the setting plus 100.** All three limits were offset by exactly 100; whether the gateway
  keeps a 100 W margin or the field is simply encoded that way is unknown.
- **The gateway applies the setting and reports it.** It acknowledged 8 of the 9 settings with `01` (16 bytes, command
  `00 21`); the unacknowledged one was a repeat. The next meter report carried the new limit word at offset 34 and the new mode at offset 44 (8.5).
- **Turning export control off changes only the mode.** The limit word stayed at the previous limit (600) and the
  report's offset 14 stayed 2000, although the off command sends `ff ff` and 0 for them.
- **Repeats are harmless as far as seen.** The same 0 W setting arrived three times within 20 seconds, apparently from
  repeated saves in the app.
- **Effect on the broadcast (8.6): not yet observed.** During both captures the household drew 2,500–3,600 W, which
  holds the broadcast at its ceiling whatever the setting.

Worked examples, with the device ID replaced by `0xFEEDFACE` and both checksums recomputed:

```text
7910000021cefaedfeffffffffd0070158020002001498    setting: on, 500 W (limit word 600)
7910000021cefaedfeffffffff000001ffff000100e016    setting: off
7909000021ffffffffcefaedfe01da0e                  gateway's acknowledgement
7908000020cefaedfeffffffffd70f                    report request
```

A meter report on request with the 500 W setting in effect (limit word `58 02` = 600 at offset 34, mode `02` at 44):

```text
792b000020ffffffffcefaedfe01d0077e06780055640378e309b30c0000a4063f04580200000000006d176402020101e238
```
