"""
Decoder for the binary telemetry frames that NEP microinverters upload.

An inverter sends one binary frame per HTTP ``POST`` to ``www.nepviewer.net``. Two paths exist, each with its own
fixed-length layout:

* ``/i.php`` — 45-byte frames from the single-input BDM-400 and the dual-input (two MPPT channel) BDM-800. Both
  models use the identical layout, but their power and energy fields need different scale factors, and nothing in
  the frame says which model sent it, so the caller must say.
* ``/t.php`` — 69-byte frames from the three-input BDM-1200-LV. After the fields shared with ``/i.php`` it carries
  three 6-byte groups, one per PV input, each starting with that input's AC power and energy counter.

Framing, common to both layouts: byte 0 is the start byte ``0x79``; offsets 1-2 hold a length-like word (38 on
``/i.php``, 62 seen on ``/t.php``); offsets 3-4 hold the command bytes ``40 14``; the last two bytes are checksums.
All multi-byte numbers are little-endian.

Checksums: over every byte strictly between the start byte and the two checksum bytes, the second-to-last byte is
the arithmetic sum modulo 256 and the last byte is the bitwise exclusive-or. The checksums are the integrity
guarantee. Several header fields that look constant are not (the ``/i.php`` gateway field at offsets 5-12 differs
between the BDM-400 and BDM-800, and the marker at offsets 15-18 changes after a reset), so they are never checked.
On ``/t.php``, offsets 15-18 hold the device ID of the site's BDNZ-WIFI export limiter, decoded as
:attr:`Telemetry.bdnz_id`.

Shared fields (both layouts): serial number at 19 (4 bytes), status word at 23, AC power at 25, grid frequency at
33 (raw / 256 Hz), DSP temperature at 35 (raw / 100 °C), today's energy counter at 37 and the mode word at 39.

Confidence: the BDM-800 power and energy scales were fitted against a reference meter; the BDM-400 scales are as
originally documented and never checked against a meter; the BDM-1200-LV power scale matches the NEP cloud while its
energy scale is provisional. The voltage word is not the grid RMS voltage, the ``/i.php`` "reactive power" reading
does not behave like reactive power, and which ``/i.php`` DC current byte belongs to which physical input is
unconfirmed. Decoded values are never rounded.

The cloud's reply to every upload is the local wall-clock time as 14 digits, see :func:`time_sync_reply`.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from functools import reduce
import math
from operator import xor
from typing import Final, Self, TypedDict

__all__ = [
    "BDM1200LV_WH_PER_COUNT",
    "IPHP_LENGTH",
    "START_BYTE",
    "TPHP_LENGTH",
    "Endpoint",
    "ErrorState",
    "InverterModel",
    "OperatingMode",
    "ProtocolError",
    "Telemetry",
    "checksums_valid",
    "format_serial",
    "is_framed",
    "parse_iphp",
    "parse_tphp",
    "parse_upload",
    "time_sync_reply",
]

START_BYTE: Final = 0x79
"""First byte of every frame, on both paths."""

IPHP_LENGTH: Final = 45
"""Length in bytes of an ``/i.php`` frame (BDM-400, BDM-800)."""

TPHP_LENGTH: Final = 69
"""Length in bytes of a ``/t.php`` frame (BDM-1200-LV)."""

BDM1200LV_WH_PER_COUNT: Final = 3.4
"""
Watt-hours per count of a BDM-1200-LV energy counter (total and per input). **Provisional.**

The value was fitted by integrating the AC power over one 3-hour, 40-upload capture: 632 Wh over 186 counts, with
each input's own counter agreeing at 3.39-3.42 Wh per count. Uploads arrive only every five minutes, which pins the
factor to within a few percent at best, so energy figures derived from it should be presented as provisional.
"""

# Fixed framing fields (PROTOCOL.md sections 2 and 4).
_START: Final = bytes((START_BYTE,))
_COMMAND: Final = b"\x40\x14"
_IPHP_LENGTH_WORD: Final = 38
_IPHP_WORD_13: Final = 28
_CHECKSUM_MIN_LENGTH: Final = 4

# Shared field offsets (PROTOCOL.md section 3).
_OFF_SERIAL: Final = 19
_OFF_STATUS: Final = 23
_OFF_AC_POWER: Final = 25
_OFF_FREQUENCY: Final = 33
_OFF_TEMPERATURE: Final = 35
_OFF_ENERGY: Final = 37
_OFF_MODE: Final = 39

# /i.php-only offsets (PROTOCOL.md section 4.1).
_OFF_IPHP_VOLTAGE: Final = 27
_OFF_IPHP_DC_CH1: Final = 31
_OFF_IPHP_DC_CH2: Final = 32
_OFF_IPHP_REACTIVE: Final = 41

# /t.php-only offsets (PROTOCOL.md section 4.2).
_OFF_TPHP_BDNZ_ID: Final = 15
_OFF_TPHP_INPUT_GROUPS: Final = (43, 49, 55)
_OFF_TPHP_VOLTAGE: Final = 53

_FREQUENCY_DIVISOR: Final = 256
_TEMPERATURE_DIVISOR: Final = 100
_IPHP_VOLTAGE_DIVISOR: Final = 25.6
_TPHP_VOLTAGE_DIVISOR: Final = 51.2
_DC_CURRENT_DIVISOR: Final = 10
_REACTIVE_DIVISOR: Final = 100


class ProtocolError(ValueError):
    """A payload is not a valid frame of the expected layout; the message says what is wrong."""


class Endpoint(StrEnum):
    """The upload path, which determines the frame layout."""

    IPHP = "/i.php"
    """45-byte layout used by the BDM-400 and BDM-800."""

    TPHP = "/t.php"
    """69-byte layout used by the BDM-1200-LV."""


class InverterModel(StrEnum):
    """
    A supported inverter model, which selects the scale factors for power and energy.

    The ``/i.php`` frame does not identify the model, so the BDM-400 and BDM-800 can only be told apart by
    configuration. Only the BDM-1200-LV uses ``/t.php``.
    """

    BDM_400 = "BDM-400"
    """Single PV input, ``/i.php``. Scales as originally documented; never checked against a meter."""

    BDM_800 = "BDM-800"
    """Two PV inputs (two MPPT channels), ``/i.php``. Scales fitted against a reference meter over three days."""

    BDM_1200_LV = "BDM-1200-LV"
    """Three PV inputs, ``/t.php``. Power matches the NEP cloud; energy scale is provisional."""

    @classmethod
    def from_name(cls, name: str) -> Self | None:
        """
        Look up a model by a loosely written name.

        Case and every character that is not a letter or digit are ignored, so ``"BDM-800"``, ``"bdm800"`` and
        ``"BDM 800"`` are the same. ``"BDM1200"`` is accepted as a short form of the BDM-1200-LV.

        Args:
            name: The name to look up.

        Returns:
            The matching model, or ``None`` if the name matches no supported model.
        """
        value = _MODEL_ALIASES.get("".join(char for char in name if char.isalnum()).casefold())
        return None if value is None else cls(value)

    @property
    def endpoint(self) -> Endpoint:
        """The path this model uploads to: ``/t.php`` for the BDM-1200-LV, ``/i.php`` otherwise."""
        return _MODEL_ENDPOINTS[self]

    def scale_power_w(self, raw: int) -> float:
        """
        Convert a raw AC power reading (total or per input) to watts.

        BDM-400: raw / 100, as originally documented. BDM-800: raw / (25 * π), fitted against a reference meter (the
        BDM-400 factor read low by 4/π on this model). BDM-1200-LV: raw / 25.6, which matches the NEP cloud.

        Args:
            raw: The unsigned 16-bit raw reading.

        Returns:
            The power in watts, not rounded.
        """
        return raw / _POWER_DIVISORS[self]

    def scale_energy_wh(self, raw: int) -> float:
        """
        Convert a raw energy counter (total or per input) to watt-hours.

        BDM-400: raw * 0.2, as originally documented. BDM-800: raw * 0.2308, fitted against a reference meter.
        BDM-1200-LV: raw * :data:`BDM1200LV_WH_PER_COUNT` (3.4), which is provisional.

        Args:
            raw: The unsigned 16-bit raw counter.

        Returns:
            The energy in watt-hours, not rounded.
        """
        return raw * _ENERGY_WH_PER_COUNT[self]


# Normalised name (letters and digits only, case-folded) -> model value.
_MODEL_ALIASES: Final[dict[str, str]] = {
    "bdm400": "BDM-400",
    "bdm800": "BDM-800",
    "bdm1200lv": "BDM-1200-LV",
    "bdm1200": "BDM-1200-LV",
}

_MODEL_ENDPOINTS: Final[dict[InverterModel, Endpoint]] = {
    InverterModel.BDM_400: Endpoint.IPHP,
    InverterModel.BDM_800: Endpoint.IPHP,
    InverterModel.BDM_1200_LV: Endpoint.TPHP,
}

_POWER_DIVISORS: Final[dict[InverterModel, float]] = {
    InverterModel.BDM_400: 100.0,
    InverterModel.BDM_800: 25 * math.pi,
    InverterModel.BDM_1200_LV: 25.6,
}

_ENERGY_WH_PER_COUNT: Final[dict[InverterModel, float]] = {
    InverterModel.BDM_400: 0.2,
    InverterModel.BDM_800: 0.2308,
    InverterModel.BDM_1200_LV: BDM1200LV_WH_PER_COUNT,
}


class ErrorState(StrEnum):
    """The grid condition reported in the status word (offset 23)."""

    OK = "ok"
    """Status ``0x0000``: normal."""

    GRID_LOSS = "grid_loss"
    """Status ``0x0020``: the grid is lost."""

    ANTI_ISLANDING_SYNC = "anti_islanding_sync"
    """Status ``0x0004``: re-synchronising to the grid (anti-islanding)."""

    UNKNOWN = "unknown"
    """Any other status value; its meaning is not known."""


class OperatingMode(StrEnum):
    """
    The inverter state given by the low byte of the mode word (offset 39).

    Only the low byte has a known meaning, and only on the ``/i.php`` models; the high byte is not understood.
    """

    DEEP_SLEEP = "deep_sleep"
    """Low byte ``0x01`` on both ``/i.php`` models."""

    AWAKE_STANDBY = "awake_standby"
    """Low byte ``0x04`` on both ``/i.php`` models."""

    ACTIVE_STANDBY = "active_standby"
    """Low byte ``0x05`` on the BDM-400 (seen during a grid event)."""

    GENERATING = "generating"
    """Low byte ``0x06`` on both ``/i.php`` models, and ``0x05`` on the BDM-800, which reports it all day."""

    UNKNOWN = "unknown"
    """Any other low byte; its meaning is not known."""


_ERROR_STATES: Final[dict[int, ErrorState]] = {
    0x0000: ErrorState.OK,
    0x0020: ErrorState.GRID_LOSS,
    0x0004: ErrorState.ANTI_ISLANDING_SYNC,
}

_MODES_BDM400_COLUMN: Final[dict[int, OperatingMode]] = {
    0x01: OperatingMode.DEEP_SLEEP,
    0x04: OperatingMode.AWAKE_STANDBY,
    0x05: OperatingMode.ACTIVE_STANDBY,
    0x06: OperatingMode.GENERATING,
}

_MODES_BDM800_COLUMN: Final[dict[int, OperatingMode]] = {
    **_MODES_BDM400_COLUMN,
    0x05: OperatingMode.GENERATING,
}


@dataclass(frozen=True, slots=True, kw_only=True)
class Telemetry:
    """
    One decoded upload frame. All values are scaled but never rounded.

    Fields that only one layout carries keep their zero defaults on the other layout.
    """

    endpoint: Endpoint
    """The path, and so the layout, the frame was decoded as."""

    model: InverterModel
    """The model whose scale factors were applied. For ``/t.php`` always the BDM-1200-LV."""

    serial_number: int
    """Inverter serial number (offset 19, unsigned 32-bit). Displayed with :func:`format_serial`."""

    status_code: int
    """The raw 16-bit status word (offset 23); see :attr:`error_state`."""

    ac_power_w: float
    """AC output power in watts (offset 25); on ``/t.php`` the total of all inputs. Scale per model, see section 5."""

    voltage_v: float
    """
    The voltage word, scaled to volts — **not** the grid RMS voltage.

    ``/i.php`` offset 27 (raw / 25.6), ``/t.php`` offset 53 (raw / 51.2). On the BDM-800, measured against a meter,
    it rests near half the grid peak voltage at near-zero output and falls as output rises, matching grid voltage only
    around 400-550 W. On the BDM-1200-LV it varies with which input is active. On the BDM-400 it was originally read
    as grid voltage but never checked against a meter. Treat it as an internal diagnostic.
    """

    ac_frequency_hz: float
    """
    Grid frequency in hertz (offset 33, raw / 256).

    The scale is correct, but the inverter counts against its own oscillator and can read a few tenths of a percent low.
    """

    temperature_c: float
    """Internal (DSP) temperature in degrees Celsius (offset 35, raw / 100)."""

    daily_energy_wh: float
    """
    Energy produced today in watt-hours (offset 37); on ``/t.php`` the total of all inputs. Scale per model.

    The counter resets when the inverter wakes in the morning, not at midnight, and only increases within a day; after
    a complete loss of DC power it can come back with an older, lower value. The BDM-1200-LV scale is provisional.
    """

    mode_word: int
    """The raw 16-bit mode word (offset 39); only its low byte is understood, see :attr:`operating_mode`."""

    dc_current_ch1_a: float = 0.0
    """
    ``/i.php`` only: DC current of channel 1 in amperes (offset 31, one byte, raw / 10).

    Always 0 on the single-input BDM-400. Which physical input this byte belongs to on the BDM-800 is unconfirmed.
    """

    dc_current_ch2_a: float = 0.0
    """
    ``/i.php`` only: DC current of channel 2 in amperes (offset 32, one byte, raw / 10).

    Carries the BDM-400's only input. Which physical input this byte belongs to on the BDM-800 is unconfirmed.
    """

    reactive_power_var: float = 0.0
    """
    ``/i.php`` only: a reading labelled reactive power, in var (offset 41, signed 16-bit, raw / 100).

    It does not behave like reactive power: it reports large values while the output relay is open, and its unsigned
    reading rises steadily with output power. Treat it as an unexplained diagnostic.
    """

    pv_input_power_w: tuple[float, float, float] = (0.0, 0.0, 0.0)
    """
    ``/t.php`` only: AC power of inputs 1, 2 and 3 in watts (offsets 43, 49, 55).

    In every capture they add up to :attr:`ac_power_w` to within 0.1 W.
    """

    pv_input_energy_wh: tuple[float, float, float] = (0.0, 0.0, 0.0)
    """
    ``/t.php`` only: energy today of inputs 1, 2 and 3 in watt-hours (offsets 45, 51, 57). Provisional scale.

    In every capture the three raw counters add up to the total counter to within two counts.
    """

    bdnz_id: int | None = None
    """
    ``/t.php`` only: device ID of the site's BDNZ-WIFI export limiter (offsets 15-18, unsigned 32-bit).

    In all 41 frames of the maintainer's capture these bytes held the ID of the BDNZ-WIFI gateway installed at the same
    site, stored little-endian exactly as the gateway stores its own ID (PROTOCOL.md sections 4.2 and 8.2). What they
    hold when an inverter has no gateway, or after it is paired with another, has not been observed, so the value is
    reported as read. ``None`` on ``/i.php``, whose bytes 15-18 are a marker. Displayed with :attr:`bdnz_hex`.
    """

    raw: bytes = field(repr=False)
    """The exact frame that was decoded: the first 45 or 69 bytes of the payload."""

    @property
    def dc_current_a(self) -> float:
        """Total DC current in amperes, channel 1 plus channel 2. Reliable even where the channel order is not."""
        return self.dc_current_ch1_a + self.dc_current_ch2_a

    @property
    def error_state(self) -> ErrorState:
        """The grid condition named by :attr:`status_code`; :attr:`ErrorState.UNKNOWN` for unlisted values."""
        return _ERROR_STATES.get(self.status_code, ErrorState.UNKNOWN)

    @property
    def operating_mode(self) -> OperatingMode:
        """
        The state named by the low byte of :attr:`mode_word`, read in this model's column.

        A BDM-800 reports ``0x05`` while generating; on a BDM-400 the same byte means active standby. The BDM-1200-LV
        mode word is not decoded; for it the BDM-400 column is used and callers should ignore the result.
        """
        table = _MODES_BDM800_COLUMN if self.model is InverterModel.BDM_800 else _MODES_BDM400_COLUMN
        return table.get(self.mode_word & 0xFF, OperatingMode.UNKNOWN)

    @property
    def serial_hex(self) -> str:
        """The serial number as 8 lowercase hex digits."""
        return format_serial(self.serial_number)

    @property
    def bdnz_hex(self) -> str | None:
        """
        The BDNZ-WIFI device ID as 8 lowercase hex digits, or ``None`` when the frame carries none.

        The gateway itself prints its ID in uppercase (in its MQTT topics and its host name ``MI-<ID>``); lowercase
        here matches :attr:`serial_hex`.
        """
        return None if self.bdnz_id is None else format_serial(self.bdnz_id)


def format_serial(serial_number: int) -> str:
    """
    Format a serial number the way it is displayed: 8 lowercase hex digits, zero-padded.

    Args:
        serial_number: The unsigned 32-bit serial number.

    Returns:
        The serial as text, e.g. ``"deadbeef"`` or ``"00001234"``.
    """
    return f"{serial_number:08x}"


def checksums_valid(frame: bytes) -> bool:
    """
    Check both checksums of a frame over the whole of the given bytes.

    The checked bytes are those strictly between the start byte and the last two bytes. The second-to-last byte must
    be their sum modulo 256 and the last byte their exclusive-or. The start byte itself is not inspected.

    Args:
        frame: The complete frame, including start byte and checksums.

    Returns:
        ``True`` if both checksums match; ``False`` otherwise, and for anything shorter than 4 bytes.
    """
    if len(frame) < _CHECKSUM_MIN_LENGTH:
        return False
    body = frame[1:-2]
    return sum(body) % 256 == frame[-2] and reduce(xor, body, 0) == frame[-1]


def is_framed(payload: bytes) -> bool:
    """
    Tell whether a payload looks like an intact frame of any layout.

    Used to decide whether a payload of unknown layout is still worth forwarding. Never raises.

    Args:
        payload: The request body.

    Returns:
        ``True`` if it starts with :data:`START_BYTE` and its checksums over the whole payload are valid.
    """
    return payload[:1] == _START and checksums_valid(payload)


def _frame(payload: bytes, length: int) -> bytes:
    """
    Cut a frame of a known length from a payload and check its start byte and checksums.

    Args:
        payload: The request body; bytes after the first ``length`` are ignored.
        length: The layout's frame length.

    Returns:
        The first ``length`` bytes of the payload.

    Raises:
        ProtocolError: If the payload is too short, the start byte is wrong or a checksum does not match, checked in
            that order.
    """
    if len(payload) < length:
        raise ProtocolError(f"payload too short: expected {length} bytes, got {len(payload)}")
    frame = bytes(payload[:length])
    if frame[0] != START_BYTE:
        raise ProtocolError(f"bad start byte 0x{frame[0]:02x}")
    if not checksums_valid(frame):
        raise ProtocolError("checksum mismatch")
    return frame


def _u16(frame: bytes, offset: int) -> int:
    """Read an unsigned little-endian 16-bit word."""
    return int.from_bytes(frame[offset : offset + 2], "little")


class _SharedFields(TypedDict):
    """Keyword arguments for :class:`Telemetry` decoded from the fields both layouts share."""

    serial_number: int
    status_code: int
    ac_power_w: float
    ac_frequency_hz: float
    temperature_c: float
    daily_energy_wh: float
    mode_word: int


def _shared_fields(frame: bytes, model: InverterModel) -> _SharedFields:
    """
    Decode the fields that both layouts carry at the same offsets (PROTOCOL.md section 3).

    Args:
        frame: A checked frame of either layout.
        model: The model whose power and energy scales apply.

    Returns:
        Keyword arguments for :class:`Telemetry`.
    """
    return _SharedFields(
        serial_number=int.from_bytes(frame[_OFF_SERIAL : _OFF_SERIAL + 4], "little"),
        status_code=_u16(frame, _OFF_STATUS),
        ac_power_w=model.scale_power_w(_u16(frame, _OFF_AC_POWER)),
        ac_frequency_hz=_u16(frame, _OFF_FREQUENCY) / _FREQUENCY_DIVISOR,
        temperature_c=_u16(frame, _OFF_TEMPERATURE) / _TEMPERATURE_DIVISOR,
        daily_energy_wh=model.scale_energy_wh(_u16(frame, _OFF_ENERGY)),
        mode_word=_u16(frame, _OFF_MODE),
    )


def parse_iphp(payload: bytes, model: InverterModel) -> Telemetry:
    """
    Decode an ``/i.php`` frame (BDM-400, BDM-800).

    Besides start byte and checksums, offsets 1-2 must hold 38, offsets 3-4 the command ``40 14`` and offsets 13-14
    hold 28. The gateway field (offsets 5-12) and marker (offsets 15-18) are deliberately not checked, because they
    differ between models and after a reset.

    Args:
        payload: The request body. Only its first 45 bytes are decoded; anything after them is ignored.
        model: The model whose scales to apply; the frame itself does not identify it.

    Returns:
        The decoded telemetry, with :attr:`Telemetry.raw` holding the 45 decoded bytes.

    Raises:
        ProtocolError: If the payload is shorter than 45 bytes, does not start with ``0x79``, fails a checksum, or
            has a wrong fixed header field (message contains ``header``), checked in that order.
    """
    frame = _frame(payload, IPHP_LENGTH)
    if _u16(frame, 1) != _IPHP_LENGTH_WORD:
        raise ProtocolError(f"bad /i.php header: length word {_u16(frame, 1)}, expected {_IPHP_LENGTH_WORD}")
    if frame[3:5] != _COMMAND:
        raise ProtocolError(f"bad /i.php header: command bytes {frame[3:5].hex(' ')}, expected {_COMMAND.hex(' ')}")
    if _u16(frame, 13) != _IPHP_WORD_13:
        raise ProtocolError(f"bad /i.php header: word at offset 13 is {_u16(frame, 13)}, expected {_IPHP_WORD_13}")
    return Telemetry(
        endpoint=Endpoint.IPHP,
        model=model,
        **_shared_fields(frame, model),
        voltage_v=_u16(frame, _OFF_IPHP_VOLTAGE) / _IPHP_VOLTAGE_DIVISOR,
        dc_current_ch1_a=frame[_OFF_IPHP_DC_CH1] / _DC_CURRENT_DIVISOR,
        dc_current_ch2_a=frame[_OFF_IPHP_DC_CH2] / _DC_CURRENT_DIVISOR,
        reactive_power_var=int.from_bytes(frame[_OFF_IPHP_REACTIVE : _OFF_IPHP_REACTIVE + 2], "little", signed=True)
        / _REACTIVE_DIVISOR,
        raw=frame,
    )


def parse_tphp(payload: bytes) -> Telemetry:
    """
    Decode a ``/t.php`` frame (BDM-1200-LV); the BDM-1200-LV scales always apply.

    Besides start byte and checksums only the command bytes ``40 14`` at offsets 3-4 are checked. Offsets 1-2 and
    13-14 have been seen from a single inverter only and are not checked.

    Args:
        payload: The request body. Only its first 69 bytes are decoded; anything after them is ignored.

    Returns:
        The decoded telemetry, with per-input power and energy, the BDNZ-WIFI device ID, and
        :attr:`Telemetry.raw` holding the 69 decoded bytes.

    Raises:
        ProtocolError: If the payload is shorter than 69 bytes, does not start with ``0x79``, fails a checksum, or
            has wrong command bytes (message contains ``command``), checked in that order.
    """
    frame = _frame(payload, TPHP_LENGTH)
    if frame[3:5] != _COMMAND:
        raise ProtocolError(f"bad /t.php command bytes {frame[3:5].hex(' ')}, expected {_COMMAND.hex(' ')}")
    model = InverterModel.BDM_1200_LV
    first, second, third = _OFF_TPHP_INPUT_GROUPS
    return Telemetry(
        endpoint=Endpoint.TPHP,
        model=model,
        **_shared_fields(frame, model),
        voltage_v=_u16(frame, _OFF_TPHP_VOLTAGE) / _TPHP_VOLTAGE_DIVISOR,
        pv_input_power_w=(
            model.scale_power_w(_u16(frame, first)),
            model.scale_power_w(_u16(frame, second)),
            model.scale_power_w(_u16(frame, third)),
        ),
        pv_input_energy_wh=(
            model.scale_energy_wh(_u16(frame, first + 2)),
            model.scale_energy_wh(_u16(frame, second + 2)),
            model.scale_energy_wh(_u16(frame, third + 2)),
        ),
        bdnz_id=int.from_bytes(frame[_OFF_TPHP_BDNZ_ID : _OFF_TPHP_BDNZ_ID + 4], "little"),
        raw=frame,
    )


def parse_upload(path: str, payload: bytes, iphp_model: InverterModel) -> Telemetry:
    """
    Decode an upload according to the path it was posted to.

    Args:
        path: The request path, exactly ``/i.php`` or ``/t.php`` (no query string).
        payload: The request body.
        iphp_model: The model to assume for ``/i.php``; ignored for ``/t.php``, which is always the BDM-1200-LV.

    Returns:
        The decoded telemetry.

    Raises:
        ProtocolError: If the path is not an upload path, or the payload is not a valid frame for it.
    """
    if path == Endpoint.IPHP:
        return parse_iphp(payload, iphp_model)
    if path == Endpoint.TPHP:
        return parse_tphp(payload)
    raise ProtocolError(f"{path!r} is not an upload path")


def time_sync_reply(now: datetime) -> str:
    """
    Build the body of the reply to an upload, from which the inverter sets its clock.

    Args:
        now: The current local time. Its wall-clock fields are used as given; any time zone is ignored, not converted.

    Returns:
        14 ASCII digits ``YYYYMMDDHHMMSS``, e.g. ``"20261211090427"`` for 9:04:27 on 11 December 2026.
    """
    return f"{now.year:04d}{now.month:02d}{now.day:02d}{now.hour:02d}{now.minute:02d}{now.second:02d}"
