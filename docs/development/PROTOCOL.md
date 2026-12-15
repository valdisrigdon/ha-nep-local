# NEP microinverter upload protocol

A description of the binary telemetry that NEP microinverters send to the NEP cloud, written so that a decoder can be
built from it alone. It states observed facts about the device's behaviour — byte positions, number formats, scale
factors, value meanings — and how confident each one is. It contains no program code.

Sources of the facts: packet captures of real inverters, comparison of decoded values against an independent
energy meter, and against the NEP cloud's own displayed values. These measurements were published by the
nep-local-gw project, whose contributors did the reverse engineering.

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
| 15     | 4    |          | Varies; no known telemetry                                         |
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

The first upload of the 40-upload capture (serial replaced by `0xdeadbeef`, the bytes at offsets 15–18 by
`0xfeedface`, checksums recomputed):

```text
793e004014ffffffffffffffff3400cefaedfeefbeadde0000ee09891b200800011a3cff0a130005ec891b3c0306009a
1b61030600581b500306000000000000009c89c963
```

(one line; wrapped here). Decoded:

| Field          | Bytes         | Raw    | Value                          |
| -------------- | ------------- | ------ | ------------------------------ |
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
