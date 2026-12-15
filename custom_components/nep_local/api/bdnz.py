"""
Decoder for the broadcast a BDNZ-WIFI export limiter sends on the local network.

The BDNZ-WIFI measures the household's supply and tells the site's inverters how much they may produce. About every
1.8 seconds it sends one 30-byte frame from UDP port 8900 to the local broadcast address, port 8900 (PROTOCOL.md
section 8.6). The frame uses the inverter uploads' framing: start byte ``0x79``, a little-endian length word at
offsets 1-2 equal to the frame length minus 7 (23), the command bytes ``40 15`` at offsets 3-4, and the sum and
exclusive-or checksums in the last two bytes.

Fields: the limiter's device ID at offset 20 (unsigned 32-bit, little-endian, the ID a BDM-1200-LV reports at its own
offsets 15-18) and a control value at offset 24 (unsigned 16-bit). The control value follows household load within
seconds, in steps of 4 between 1,344 and a ceiling of 1,600 in every capture; it is not watts. It is probably the
output limit sent to the inverters, which is unconfirmed, so it is reported raw. Offset 26 always holds the control
value plus ``0x593d`` and carries nothing of its own; the remaining bytes were constant in every capture. None of them
is checked: the checksums are the integrity guarantee, as for the uploads.

Like ``protocol.py``, this module has no Home Assistant import.
"""

from dataclasses import dataclass, field
from typing import Final

from .protocol import START_BYTE, ProtocolError, checksums_valid, format_serial

__all__ = ["BDNZ_BROADCAST_LENGTH", "BDNZ_BROADCAST_PORT", "BdnzBroadcast", "parse_bdnz_broadcast"]

BDNZ_BROADCAST_PORT: Final = 8900
"""The UDP port the limiter sends from and to."""

BDNZ_BROADCAST_LENGTH: Final = 30
"""Length in bytes of one broadcast frame."""

_LENGTH_WORD: Final = BDNZ_BROADCAST_LENGTH - 7
_COMMAND: Final = b"\x40\x15"
_OFF_BDNZ_ID: Final = 20
_OFF_CONTROL_VALUE: Final = 24


@dataclass(frozen=True, slots=True, kw_only=True)
class BdnzBroadcast:
    """One decoded broadcast."""

    bdnz_id: int
    """The limiter's device ID (offset 20, unsigned 32-bit). Displayed with :attr:`bdnz_hex`."""

    control_value: int
    """
    The control value (offset 24, unsigned 16-bit), raw and unitless.

    It rises within seconds when household load rises, by about 170 counts per 1,000 W, and stops at a ceiling of
    1,600. Probably the output limit the limiter sends its inverters; not confirmed, because no capture had the
    inverters producing anywhere near it.
    """

    raw: bytes = field(repr=False)
    """The exact frame that was decoded."""

    @property
    def bdnz_hex(self) -> str:
        """The device ID as 8 lowercase hex digits, the same form as :attr:`Telemetry.bdnz_hex`."""
        return format_serial(self.bdnz_id)


def parse_bdnz_broadcast(payload: bytes) -> BdnzBroadcast:
    """
    Decode one broadcast datagram.

    A datagram arrives whole, so it must be exactly 30 bytes; nothing is cut from a longer one.

    Args:
        payload: The datagram.

    Returns:
        The decoded broadcast.

    Raises:
        ProtocolError: If the datagram is not 30 bytes, does not start with ``0x79``, fails a checksum, or has a
            wrong length word or command bytes (message contains ``header``), checked in that order.

    """
    if len(payload) != BDNZ_BROADCAST_LENGTH:
        raise ProtocolError(f"broadcast must be {BDNZ_BROADCAST_LENGTH} bytes, got {len(payload)}")
    frame = bytes(payload)
    if frame[0] != START_BYTE:
        raise ProtocolError(f"bad start byte 0x{frame[0]:02x}")
    if not checksums_valid(frame):
        raise ProtocolError("checksum mismatch")
    if (length_word := int.from_bytes(frame[1:3], "little")) != _LENGTH_WORD:
        raise ProtocolError(f"bad broadcast header: length word {length_word}, expected {_LENGTH_WORD}")
    if frame[3:5] != _COMMAND:
        raise ProtocolError(f"bad broadcast header: command bytes {frame[3:5].hex(' ')}, expected {_COMMAND.hex(' ')}")
    return BdnzBroadcast(
        bdnz_id=int.from_bytes(frame[_OFF_BDNZ_ID : _OFF_BDNZ_ID + 4], "little"),
        control_value=int.from_bytes(frame[_OFF_CONTROL_VALUE : _OFF_CONTROL_VALUE + 2], "little"),
        raw=frame,
    )
