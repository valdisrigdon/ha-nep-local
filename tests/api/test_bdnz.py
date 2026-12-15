"""Tests for custom_components.nep_local.api.bdnz, written from PROTOCOL.md sections 2 and 8."""

import dataclasses

import pytest

from custom_components.nep_local.api.bdnz import (
    BDNZ_BROADCAST_LENGTH,
    BDNZ_BROADCAST_PORT,
    BdnzBroadcast,
    parse_bdnz_broadcast,
)
from custom_components.nep_local.api.protocol import ProtocolError

pytestmark = pytest.mark.unit

# PROTOCOL.md section 8.7: two consecutive broadcasts, device ID 0xFEEDFACE, control values 1,596 and 1,600.
EXAMPLE_1596 = bytes.fromhex("7917004015000000aaaaaaaa00001600aaaaaaaacefaedfe3c06795f9f6f")
EXAMPLE_1600 = bytes.fromhex("7917004015000000aaaaaaaa00001600aaaaaaaacefaedfe40067d5fa717")


def seal(without_checksums: bytes) -> bytes:
    """Append the additive and XOR checksums computed over everything after the start byte."""
    total = 0
    parity = 0
    for byte in without_checksums[1:]:
        total = (total + byte) & 0xFF
        parity ^= byte
    return without_checksums + bytes([total, parity])


def build(
    *, bdnz_id: int = 0xFEEDFACE, value: int = 1536, length_word: int = 23, command: bytes = b"\x40\x15"
) -> bytes:
    """Build a broadcast as section 8.6 lays it out, with the constant bytes as captured."""
    body = (
        b"\x79"
        + length_word.to_bytes(2, "little")
        + command
        + bytes.fromhex("000000aaaaaaaa00001600aaaaaaaa")
        + bdnz_id.to_bytes(4, "little")
        + value.to_bytes(2, "little")
        + ((value + 0x593D) & 0xFFFF).to_bytes(2, "little")
    )
    return seal(body)


def test_constants() -> None:
    assert BDNZ_BROADCAST_PORT == 8900
    assert BDNZ_BROADCAST_LENGTH == 30


@pytest.mark.parametrize(("frame", "value"), [(EXAMPLE_1596, 1596), (EXAMPLE_1600, 1600)])
def test_worked_examples(frame: bytes, value: int) -> None:
    broadcast = parse_bdnz_broadcast(frame)

    assert broadcast.bdnz_id == 0xFEEDFACE
    assert broadcast.bdnz_hex == "feedface"
    assert broadcast.control_value == value
    assert broadcast.raw == frame


def test_builder_reproduces_the_worked_example() -> None:
    assert build(value=1596) == EXAMPLE_1596


@pytest.mark.parametrize(("bdnz_id", "value"), [(0, 0), (0x00000001, 1344), (0xFFFFFFFF, 0xFFFF)])
def test_round_trip(bdnz_id: int, value: int) -> None:
    broadcast = parse_bdnz_broadcast(build(bdnz_id=bdnz_id, value=value))

    assert broadcast.bdnz_id == bdnz_id
    assert broadcast.bdnz_hex == f"{bdnz_id:08x}"
    assert broadcast.control_value == value


@pytest.mark.parametrize("length", [0, 1, 29, 31, 69])
def test_rejects_wrong_length(length: int) -> None:
    payload = (EXAMPLE_1600 * 3)[:length]

    with pytest.raises(ProtocolError, match=f"must be 30 bytes, got {length}"):
        parse_bdnz_broadcast(payload)


def test_rejects_wrong_start_byte() -> None:
    with pytest.raises(ProtocolError, match="bad start byte 0x7a"):
        parse_bdnz_broadcast(b"\x7a" + EXAMPLE_1600[1:])


@pytest.mark.parametrize("index", [1, 4, 20, 24, 27, 28, 29])
def test_rejects_a_corrupted_byte(index: int) -> None:
    corrupted = bytearray(EXAMPLE_1600)
    corrupted[index] ^= 0x01

    with pytest.raises(ProtocolError, match="checksum mismatch"):
        parse_bdnz_broadcast(bytes(corrupted))


def test_rejects_wrong_length_word() -> None:
    with pytest.raises(ProtocolError, match="header"):
        parse_bdnz_broadcast(build(length_word=24))


@pytest.mark.parametrize("command", [b"\x40\x14", b"\x00\x22", b"\x00\x55"])
def test_rejects_other_commands(command: bytes) -> None:
    with pytest.raises(ProtocolError, match="header"):
        parse_bdnz_broadcast(build(command=command))


def test_repr_excludes_raw() -> None:
    assert "raw=" not in repr(parse_bdnz_broadcast(EXAMPLE_1600))
    assert dataclasses.fields(BdnzBroadcast)[-1].name == "raw"
