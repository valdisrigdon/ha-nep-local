"""Tests for custom_components.nep_local.api.protocol, written from spec/PROTOCOL.md and spec/INTERFACE.md."""

import dataclasses
from datetime import UTC, datetime, timedelta, timezone
import itertools
import math
from pathlib import Path
import random
import re
import struct

import pytest

from custom_components.nep_local.api.protocol import (
    BDM1200LV_WH_PER_COUNT,
    IPHP_LENGTH,
    START_BYTE,
    TPHP_LENGTH,
    Endpoint,
    ErrorState,
    InverterModel,
    OperatingMode,
    ProtocolError,
    Telemetry,
    checksums_valid,
    format_serial,
    is_framed,
    parse_iphp,
    parse_tphp,
    parse_upload,
    time_sync_reply,
)

pytestmark = pytest.mark.unit

# --------------------------------------------------------------------------------------------------------------------
# Spec facts restated independently of the module under test (PROTOCOL.md sections 2, 4, 5).
# --------------------------------------------------------------------------------------------------------------------

SPEC_POWER_DIVISOR = {
    InverterModel.BDM_400: 100.0,
    InverterModel.BDM_800: 25 * math.pi,
    InverterModel.BDM_1200_LV: 25.6,
}
SPEC_WH_PER_COUNT = {
    InverterModel.BDM_400: 0.2,
    InverterModel.BDM_800: 0.2308,
    InverterModel.BDM_1200_LV: 3.4,
}
ALL_MODELS = list(InverterModel)

CAPTURE_PATH = Path(__file__).parent.parent / "fixtures" / "bdm1200lv_capture.txt"

EXAMPLE_TPHP = bytes.fromhex(
    "793e004014ffffffffffffffff3400cefaedfeefbeadde0000ee09891b200800011a3cff0a130005ec891b3c0306009a"
    "1b61030600581b500306000000000000009c89c963"
)
EXAMPLE_BDM400 = bytes.fromhex(
    "7926004014ffffffffffffffff1c00c3c3c3c3785634120000204e00180000001e003c7210dc05060038ff2e48"
)
EXAMPLE_BDM800 = bytes.fromhex(
    "792600401400000f0f0f0f00001c00c3c3c3c30df0feca0000307500170000262a00328813a00f050018fc441e"
)


def load_capture() -> list[bytes]:
    lines = CAPTURE_PATH.read_text(encoding="ascii").splitlines()
    return [bytes.fromhex(line) for line in lines if line.strip() and not line.startswith("#")]


CAPTURE = load_capture()


# --------------------------------------------------------------------------------------------------------------------
# Independent frame builder (PROTOCOL.md sections 2, 3, 4.1, 4.2).
# --------------------------------------------------------------------------------------------------------------------


def seal(without_checksums: bytes) -> bytes:
    """Append the additive and XOR checksums computed over everything after the start byte."""
    total = 0
    parity = 0
    for byte in without_checksums[1:]:
        total = (total + byte) & 0xFF
        parity ^= byte
    return without_checksums + bytes([total, parity])


@dataclasses.dataclass
class IphpFields:
    serial: int = 0x12345678
    status: int = 0
    power_raw: int = 0
    voltage_raw: int = 0
    dc_ch1_raw: int = 0
    dc_ch2_raw: int = 0
    frequency_raw: int = 15360
    temperature_raw: int = 2500
    energy_raw: int = 0
    mode_word: int = 0x0006
    reactive_raw: int = 0
    start: int = 0x79
    length_word: int = 38
    command: bytes = b"\x40\x14"
    gateway: bytes = b"\xff" * 8
    word13: int = 28
    marker: bytes = b"\xc3" * 4
    unknown29: bytes = b"\x00\x00"


IPHP_STRUCT = struct.Struct("<BH2s8sH4sIHHH2sBBHHHHh")


def build_iphp(fields: IphpFields) -> bytes:
    body = IPHP_STRUCT.pack(
        fields.start,
        fields.length_word,
        fields.command,
        fields.gateway,
        fields.word13,
        fields.marker,
        fields.serial,
        fields.status,
        fields.power_raw,
        fields.voltage_raw,
        fields.unknown29,
        fields.dc_ch1_raw,
        fields.dc_ch2_raw,
        fields.frequency_raw,
        fields.temperature_raw,
        fields.energy_raw,
        fields.mode_word,
        fields.reactive_raw,
    )
    return seal(body)


@dataclasses.dataclass
class TphpFields:
    serial: int = 0xDEADBEEF
    status: int = 0
    power_raw: int = 0
    frequency_raw: int = 15360
    temperature_raw: int = 2500
    energy_raw: int = 0
    mode_word: int = 0xEC05
    input_power_raw: tuple[int, int, int] = (0, 0, 0)
    input_energy_raw: tuple[int, int, int] = (0, 0, 0)
    voltage_raw: int = 0
    start: int = 0x79
    length_word: int = 62
    command: bytes = b"\x40\x14"
    gateway: bytes = b"\xff" * 8
    word13: int = 52
    field15: bytes = b"\x00" * 4
    unknown27: bytes = b"\x00\x00"
    unknown29: bytes = b"\x00" * 4
    unknown41: bytes = b"\x00\x00"
    unknown47: bytes = b"\x00\x00"
    zeros59: bytes = b"\x00" * 6
    unknown65: bytes = b"\x00\x00"


TPHP_STRUCT = struct.Struct("<BH2s8sH4sIHH2s4sHHHH2sHH2sHHHHH6s2s")


def build_tphp(fields: TphpFields) -> bytes:
    body = TPHP_STRUCT.pack(
        fields.start,
        fields.length_word,
        fields.command,
        fields.gateway,
        fields.word13,
        fields.field15,
        fields.serial,
        fields.status,
        fields.power_raw,
        fields.unknown27,
        fields.unknown29,
        fields.frequency_raw,
        fields.temperature_raw,
        fields.energy_raw,
        fields.mode_word,
        fields.unknown41,
        fields.input_power_raw[0],
        fields.input_energy_raw[0],
        fields.unknown47,
        fields.input_power_raw[1],
        fields.input_energy_raw[1],
        fields.voltage_raw,
        fields.input_power_raw[2],
        fields.input_energy_raw[2],
        fields.zeros59,
        fields.unknown65,
    )
    return seal(body)


def corrupt(frame: bytes, offset: int, value: int) -> bytes:
    return frame[:offset] + bytes([value]) + frame[offset + 1 :]


def random_iphp_fields(rng: random.Random) -> IphpFields:
    return IphpFields(
        serial=rng.getrandbits(32),
        status=rng.getrandbits(16),
        power_raw=rng.getrandbits(16),
        voltage_raw=rng.getrandbits(16),
        dc_ch1_raw=rng.getrandbits(8),
        dc_ch2_raw=rng.getrandbits(8),
        frequency_raw=rng.getrandbits(16),
        temperature_raw=rng.getrandbits(16),
        energy_raw=rng.getrandbits(16),
        mode_word=rng.getrandbits(16),
        reactive_raw=rng.randint(-32768, 32767),
        gateway=rng.randbytes(8),
        marker=rng.randbytes(4),
        unknown29=rng.randbytes(2),
    )


def random_tphp_fields(rng: random.Random) -> TphpFields:
    return TphpFields(
        serial=rng.getrandbits(32),
        status=rng.getrandbits(16),
        power_raw=rng.getrandbits(16),
        frequency_raw=rng.getrandbits(16),
        temperature_raw=rng.getrandbits(16),
        energy_raw=rng.getrandbits(16),
        mode_word=rng.getrandbits(16),
        input_power_raw=(rng.getrandbits(16), rng.getrandbits(16), rng.getrandbits(16)),
        input_energy_raw=(rng.getrandbits(16), rng.getrandbits(16), rng.getrandbits(16)),
        voltage_raw=rng.getrandbits(16),
        length_word=rng.getrandbits(16),
        gateway=rng.randbytes(8),
        word13=rng.getrandbits(16),
        field15=rng.randbytes(4),
        unknown27=rng.randbytes(2),
        unknown29=rng.randbytes(4),
        unknown41=rng.randbytes(2),
        unknown47=rng.randbytes(2),
        zeros59=rng.randbytes(6),
        unknown65=rng.randbytes(2),
    )


ROUND_TRIP_CASES_PER_GROUP = 100
_RNG = random.Random(20261213)
IPHP_ROUND_TRIPS = [
    pytest.param(model, random_iphp_fields(_RNG), id=f"{model}-{index}")
    for model in ALL_MODELS
    for index in range(ROUND_TRIP_CASES_PER_GROUP)
]
TPHP_ROUND_TRIPS = [
    pytest.param(random_tphp_fields(_RNG), id=f"tphp-{index}") for index in range(ROUND_TRIP_CASES_PER_GROUP)
]


# --------------------------------------------------------------------------------------------------------------------
# The builder itself reproduces the spec's worked examples.
# --------------------------------------------------------------------------------------------------------------------


def test_builder_reproduces_bdm400_example() -> None:
    fields = IphpFields(
        serial=0x12345678,
        power_raw=20000,
        voltage_raw=6144,
        dc_ch2_raw=30,
        frequency_raw=15360,
        temperature_raw=4210,
        energy_raw=1500,
        mode_word=0x0006,
        reactive_raw=-200,
    )
    assert build_iphp(fields) == EXAMPLE_BDM400


def test_builder_reproduces_bdm800_example() -> None:
    fields = IphpFields(
        serial=0xCAFEF00D,
        power_raw=30000,
        voltage_raw=5888,
        dc_ch1_raw=38,
        dc_ch2_raw=42,
        frequency_raw=12800,
        temperature_raw=5000,
        energy_raw=4000,
        mode_word=0x0005,
        reactive_raw=-1000,
        gateway=bytes.fromhex("00000f0f0f0f0000"),
    )
    assert build_iphp(fields) == EXAMPLE_BDM800


def test_builder_reproduces_bdm1200lv_example() -> None:
    fields = TphpFields(
        serial=0xDEADBEEF,
        power_raw=2542,
        frequency_raw=15386,
        temperature_raw=2815,
        energy_raw=19,
        mode_word=0xEC05,
        input_power_raw=(828, 865, 848),
        input_energy_raw=(6, 6, 6),
        voltage_raw=7000,
        field15=bytes.fromhex("cefaedfe"),
        unknown27=bytes.fromhex("891b"),
        unknown29=bytes.fromhex("20080001"),
        unknown41=bytes.fromhex("891b"),
        unknown47=bytes.fromhex("9a1b"),
        unknown65=bytes.fromhex("9c89"),
    )
    assert build_tphp(fields) == EXAMPLE_TPHP


# --------------------------------------------------------------------------------------------------------------------
# Worked examples, PROTOCOL.md section 7.
# --------------------------------------------------------------------------------------------------------------------


def test_example_tphp_decodes_every_field() -> None:
    telemetry = parse_tphp(EXAMPLE_TPHP)

    assert telemetry.endpoint is Endpoint.TPHP
    assert telemetry.model is InverterModel.BDM_1200_LV
    assert telemetry.serial_number == 3735928559
    assert telemetry.serial_hex == "deadbeef"
    assert telemetry.status_code == 0
    assert telemetry.error_state is ErrorState.OK
    assert telemetry.ac_power_w == pytest.approx(99.296875)
    assert telemetry.ac_frequency_hz == pytest.approx(60.1015625)
    assert telemetry.temperature_c == pytest.approx(28.15)
    assert telemetry.daily_energy_wh == pytest.approx(64.6)
    assert telemetry.mode_word == 0xEC05
    assert telemetry.pv_input_power_w == pytest.approx((32.34375, 33.7890625, 33.125))
    assert telemetry.pv_input_energy_wh == pytest.approx((20.4, 20.4, 20.4))
    assert telemetry.voltage_v == pytest.approx(136.71875)
    assert telemetry.dc_current_ch1_a == 0.0
    assert telemetry.dc_current_ch2_a == 0.0
    assert telemetry.dc_current_a == 0.0
    assert telemetry.reactive_power_var == 0.0
    assert telemetry.bdnz_id == 0xFEEDFACE
    assert telemetry.bdnz_hex == "feedface"
    assert telemetry.raw == EXAMPLE_TPHP


def test_example_tphp_checksum_bytes() -> None:
    assert EXAMPLE_TPHP[-2:] == bytes([0xC9, 0x63])
    assert checksums_valid(EXAMPLE_TPHP)


def test_example_bdm400_decodes_every_field() -> None:
    telemetry = parse_iphp(EXAMPLE_BDM400, InverterModel.BDM_400)

    assert telemetry.endpoint is Endpoint.IPHP
    assert telemetry.model is InverterModel.BDM_400
    assert telemetry.serial_number == 0x12345678
    assert telemetry.serial_hex == "12345678"
    assert telemetry.status_code == 0
    assert telemetry.error_state is ErrorState.OK
    assert telemetry.ac_power_w == pytest.approx(200.0)
    assert telemetry.voltage_v == pytest.approx(240.0)
    assert telemetry.dc_current_ch1_a == pytest.approx(0.0)
    assert telemetry.dc_current_ch2_a == pytest.approx(3.0)
    assert telemetry.dc_current_a == pytest.approx(3.0)
    assert telemetry.ac_frequency_hz == pytest.approx(60.0)
    assert telemetry.temperature_c == pytest.approx(42.1)
    assert telemetry.daily_energy_wh == pytest.approx(300.0)
    assert telemetry.mode_word == 0x0006
    assert telemetry.operating_mode is OperatingMode.GENERATING
    assert telemetry.reactive_power_var == pytest.approx(-2.0)
    assert telemetry.pv_input_power_w == (0.0, 0.0, 0.0)
    assert telemetry.pv_input_energy_wh == (0.0, 0.0, 0.0)
    assert telemetry.bdnz_id is None
    assert telemetry.bdnz_hex is None
    assert telemetry.raw == EXAMPLE_BDM400


def test_example_bdm400_frame_with_bdm800_scales() -> None:
    telemetry = parse_iphp(EXAMPLE_BDM400, InverterModel.BDM_800)

    assert telemetry.model is InverterModel.BDM_800
    assert telemetry.ac_power_w == pytest.approx(254.6479)
    assert telemetry.daily_energy_wh == pytest.approx(346.2)


def test_example_bdm800_decodes_every_field() -> None:
    telemetry = parse_iphp(EXAMPLE_BDM800, InverterModel.BDM_800)

    assert telemetry.endpoint is Endpoint.IPHP
    assert telemetry.model is InverterModel.BDM_800
    assert telemetry.serial_number == 0xCAFEF00D
    assert telemetry.serial_hex == "cafef00d"
    assert telemetry.status_code == 0
    assert telemetry.error_state is ErrorState.OK
    assert telemetry.ac_power_w == pytest.approx(381.9719)
    assert telemetry.voltage_v == pytest.approx(230.0)
    assert telemetry.dc_current_ch1_a == pytest.approx(3.8)
    assert telemetry.dc_current_ch2_a == pytest.approx(4.2)
    assert telemetry.dc_current_a == pytest.approx(8.0)
    assert telemetry.ac_frequency_hz == pytest.approx(50.0)
    assert telemetry.temperature_c == pytest.approx(50.0)
    assert telemetry.daily_energy_wh == pytest.approx(923.2)
    assert telemetry.mode_word == 0x0005
    assert telemetry.operating_mode is OperatingMode.GENERATING
    assert telemetry.reactive_power_var == pytest.approx(-10.0)
    assert telemetry.raw == EXAMPLE_BDM800


def test_example_bdm800_power_is_not_rounded() -> None:
    telemetry = parse_iphp(EXAMPLE_BDM800, InverterModel.BDM_800)

    assert telemetry.ac_power_w == pytest.approx(30000 / (25 * math.pi), rel=1e-15)
    assert telemetry.ac_power_w != round(telemetry.ac_power_w, 4)


# --------------------------------------------------------------------------------------------------------------------
# The 40-frame BDM-1200-LV capture.
# --------------------------------------------------------------------------------------------------------------------


def test_capture_has_forty_frames() -> None:
    assert len(CAPTURE) == 40


@pytest.mark.parametrize("frame", CAPTURE, ids=[f"frame{index:02d}" for index in range(len(CAPTURE))])
class TestCaptureFrame:
    def test_decodes_with_serial_and_normal_status(self, frame: bytes) -> None:
        telemetry = parse_tphp(frame)

        assert telemetry.serial_number == 0xDEADBEEF
        assert telemetry.serial_hex == "deadbeef"
        assert telemetry.bdnz_id == 0xFEEDFACE
        assert telemetry.error_state is ErrorState.OK

    def test_input_powers_sum_to_total(self, frame: bytes) -> None:
        telemetry = parse_tphp(frame)

        assert abs(sum(telemetry.pv_input_power_w) - telemetry.ac_power_w) <= 0.1

    def test_input_energies_sum_to_total_within_two_counts(self, frame: bytes) -> None:
        telemetry = parse_tphp(frame)
        difference_counts = (sum(telemetry.pv_input_energy_wh) - telemetry.daily_energy_wh) / BDM1200LV_WH_PER_COUNT

        assert abs(difference_counts) <= 2 + 1e-9

    def test_values_are_plausible(self, frame: bytes) -> None:
        telemetry = parse_tphp(frame)

        assert 0.0 < telemetry.ac_power_w <= 1200.0
        assert all(0.0 <= power <= 400.0 for power in telemetry.pv_input_power_w)
        assert 59.5 <= telemetry.ac_frequency_hz <= 60.5
        assert 0.0 <= telemetry.temperature_c <= 85.0


CAPTURE_PAIRS = list(itertools.pairwise(CAPTURE))


@pytest.mark.parametrize(
    ("earlier", "later"),
    CAPTURE_PAIRS,
    ids=[f"frame{index:02d}-{index + 1:02d}" for index in range(len(CAPTURE_PAIRS))],
)
def test_capture_counters_never_decrease(earlier: bytes, later: bytes) -> None:
    before = parse_tphp(earlier)
    after = parse_tphp(later)

    assert after.daily_energy_wh >= before.daily_energy_wh
    assert all(
        later_wh >= earlier_wh
        for earlier_wh, later_wh in zip(before.pv_input_energy_wh, after.pv_input_energy_wh, strict=True)
    )


def test_capture_first_frame_is_worked_example() -> None:
    assert CAPTURE[0] == EXAMPLE_TPHP


def test_capture_last_frame_exact_values() -> None:
    telemetry = parse_tphp(CAPTURE[-1])

    assert telemetry.ac_power_w == pytest.approx(499.296875)
    assert telemetry.pv_input_power_w == pytest.approx((164.296875, 168.2421875, 166.6796875))
    assert telemetry.daily_energy_wh == pytest.approx(697.0)
    assert telemetry.pv_input_energy_wh == pytest.approx((67 * 3.4, 69 * 3.4, 68 * 3.4))


# --------------------------------------------------------------------------------------------------------------------
# Round trips through the independent builder.
# --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("model", "fields"), IPHP_ROUND_TRIPS)
def test_iphp_round_trip(model: InverterModel, fields: IphpFields) -> None:
    frame = build_iphp(fields)
    telemetry = parse_iphp(frame, model)

    assert telemetry.endpoint is Endpoint.IPHP
    assert telemetry.model is model
    assert telemetry.serial_number == fields.serial
    assert telemetry.status_code == fields.status
    assert telemetry.ac_power_w == pytest.approx(fields.power_raw / SPEC_POWER_DIVISOR[model])
    assert telemetry.voltage_v == pytest.approx(fields.voltage_raw / 25.6)
    assert telemetry.dc_current_ch1_a == pytest.approx(fields.dc_ch1_raw / 10)
    assert telemetry.dc_current_ch2_a == pytest.approx(fields.dc_ch2_raw / 10)
    assert telemetry.dc_current_a == pytest.approx((fields.dc_ch1_raw + fields.dc_ch2_raw) / 10)
    assert telemetry.ac_frequency_hz == pytest.approx(fields.frequency_raw / 256)
    assert telemetry.temperature_c == pytest.approx(fields.temperature_raw / 100)
    assert telemetry.daily_energy_wh == pytest.approx(fields.energy_raw * SPEC_WH_PER_COUNT[model])
    assert telemetry.mode_word == fields.mode_word
    assert telemetry.reactive_power_var == pytest.approx(fields.reactive_raw / 100)
    assert telemetry.pv_input_power_w == (0.0, 0.0, 0.0)
    assert telemetry.pv_input_energy_wh == (0.0, 0.0, 0.0)
    assert telemetry.raw == frame


@pytest.mark.parametrize("fields", TPHP_ROUND_TRIPS)
def test_tphp_round_trip(fields: TphpFields) -> None:
    frame = build_tphp(fields)
    telemetry = parse_tphp(frame)
    model = InverterModel.BDM_1200_LV

    assert telemetry.endpoint is Endpoint.TPHP
    assert telemetry.model is model
    assert telemetry.serial_number == fields.serial
    assert telemetry.status_code == fields.status
    assert telemetry.ac_power_w == pytest.approx(fields.power_raw / SPEC_POWER_DIVISOR[model])
    assert telemetry.voltage_v == pytest.approx(fields.voltage_raw / 51.2)
    assert telemetry.ac_frequency_hz == pytest.approx(fields.frequency_raw / 256)
    assert telemetry.temperature_c == pytest.approx(fields.temperature_raw / 100)
    assert telemetry.daily_energy_wh == pytest.approx(fields.energy_raw * SPEC_WH_PER_COUNT[model])
    assert telemetry.mode_word == fields.mode_word
    assert telemetry.pv_input_power_w == pytest.approx(
        tuple(raw / SPEC_POWER_DIVISOR[model] for raw in fields.input_power_raw)
    )
    assert telemetry.pv_input_energy_wh == pytest.approx(
        tuple(raw * SPEC_WH_PER_COUNT[model] for raw in fields.input_energy_raw)
    )
    assert telemetry.bdnz_id == int.from_bytes(fields.field15, "little")
    assert telemetry.dc_current_ch1_a == 0.0
    assert telemetry.dc_current_ch2_a == 0.0
    assert telemetry.reactive_power_var == 0.0
    assert telemetry.raw == frame


def test_round_trip_case_count() -> None:
    assert len(IPHP_ROUND_TRIPS) + len(TPHP_ROUND_TRIPS) == 400


# --------------------------------------------------------------------------------------------------------------------
# Status word and mode word (PROTOCOL.md section 6).
# --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (0x0000, ErrorState.OK),
        (0x0020, ErrorState.GRID_LOSS),
        (0x0004, ErrorState.ANTI_ISLANDING_SYNC),
        (0x0001, ErrorState.UNKNOWN),
        (0x0024, ErrorState.UNKNOWN),
        (0x2000, ErrorState.UNKNOWN),
        (0xFFFF, ErrorState.UNKNOWN),
    ],
)
def test_error_state_mapping(status: int, expected: ErrorState) -> None:
    telemetry = parse_iphp(build_iphp(IphpFields(status=status)), InverterModel.BDM_400)

    assert telemetry.status_code == status
    assert telemetry.error_state is expected


def test_error_state_on_tphp() -> None:
    telemetry = parse_tphp(build_tphp(TphpFields(status=0x0020)))

    assert telemetry.error_state is ErrorState.GRID_LOSS


@pytest.mark.parametrize(
    ("model", "low_byte", "expected"),
    [
        (InverterModel.BDM_400, 0x01, OperatingMode.DEEP_SLEEP),
        (InverterModel.BDM_400, 0x04, OperatingMode.AWAKE_STANDBY),
        (InverterModel.BDM_400, 0x05, OperatingMode.ACTIVE_STANDBY),
        (InverterModel.BDM_400, 0x06, OperatingMode.GENERATING),
        (InverterModel.BDM_400, 0x00, OperatingMode.UNKNOWN),
        (InverterModel.BDM_400, 0x02, OperatingMode.UNKNOWN),
        (InverterModel.BDM_400, 0x07, OperatingMode.UNKNOWN),
        (InverterModel.BDM_400, 0xFF, OperatingMode.UNKNOWN),
        (InverterModel.BDM_800, 0x01, OperatingMode.DEEP_SLEEP),
        (InverterModel.BDM_800, 0x04, OperatingMode.AWAKE_STANDBY),
        (InverterModel.BDM_800, 0x05, OperatingMode.GENERATING),
        (InverterModel.BDM_800, 0x06, OperatingMode.GENERATING),
        (InverterModel.BDM_800, 0x00, OperatingMode.UNKNOWN),
        (InverterModel.BDM_800, 0x03, OperatingMode.UNKNOWN),
        (InverterModel.BDM_800, 0xFF, OperatingMode.UNKNOWN),
    ],
)
@pytest.mark.parametrize("high_byte", [0x00, 0x05, 0xEC, 0xFF])
def test_operating_mode_mapping(model: InverterModel, low_byte: int, high_byte: int, expected: OperatingMode) -> None:
    mode_word = high_byte << 8 | low_byte
    telemetry = parse_iphp(build_iphp(IphpFields(mode_word=mode_word)), model)

    assert telemetry.mode_word == mode_word
    assert telemetry.operating_mode is expected


def test_operating_mode_on_tphp_uses_bdm400_column() -> None:
    telemetry = parse_tphp(EXAMPLE_TPHP)

    assert telemetry.operating_mode is OperatingMode.ACTIVE_STANDBY


@pytest.mark.parametrize(("reactive_raw", "expected_var"), [(-32768, -327.68), (32767, 327.67), (-1, -0.01), (0, 0.0)])
def test_reactive_reading_is_signed(reactive_raw: int, expected_var: float) -> None:
    telemetry = parse_iphp(build_iphp(IphpFields(reactive_raw=reactive_raw)), InverterModel.BDM_400)

    assert telemetry.reactive_power_var == pytest.approx(expected_var)


def test_dc_channel_bytes_are_independent() -> None:
    telemetry = parse_iphp(build_iphp(IphpFields(dc_ch1_raw=255, dc_ch2_raw=1)), InverterModel.BDM_800)

    assert telemetry.dc_current_ch1_a == pytest.approx(25.5)
    assert telemetry.dc_current_ch2_a == pytest.approx(0.1)
    assert telemetry.dc_current_a == pytest.approx(25.6)


# --------------------------------------------------------------------------------------------------------------------
# Rejection.
# --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("length", [0, 1, 4, 44])
def test_iphp_too_short(length: int) -> None:
    with pytest.raises(ProtocolError, match=f"^payload too short: expected 45 bytes, got {length}$"):
        parse_iphp(EXAMPLE_BDM400[:length], InverterModel.BDM_400)


@pytest.mark.parametrize("length", [0, 1, 45, 68])
def test_tphp_too_short(length: int) -> None:
    with pytest.raises(ProtocolError, match=f"^payload too short: expected 69 bytes, got {length}$"):
        parse_tphp(EXAMPLE_TPHP[:length])


def test_iphp_empty_payload() -> None:
    with pytest.raises(ProtocolError, match="^payload too short: expected 45 bytes, got 0$"):
        parse_iphp(b"", InverterModel.BDM_800)


def test_tphp_given_iphp_frame_is_too_short() -> None:
    with pytest.raises(ProtocolError, match="^payload too short: expected 69 bytes, got 45$"):
        parse_tphp(EXAMPLE_BDM400)


@pytest.mark.parametrize(("start", "expected"), [(0x7A, "0x7a"), (0x00, "0x00"), (0xFF, "0xff")])
def test_iphp_bad_start_byte(start: int, expected: str) -> None:
    frame = build_iphp(IphpFields(start=start))

    with pytest.raises(ProtocolError, match=f"^bad start byte {expected}$"):
        parse_iphp(frame, InverterModel.BDM_400)


@pytest.mark.parametrize(("start", "expected"), [(0x78, "0x78"), (0x0A, "0x0a")])
def test_tphp_bad_start_byte(start: int, expected: str) -> None:
    frame = build_tphp(TphpFields(start=start))

    with pytest.raises(ProtocolError, match=f"^bad start byte {expected}$"):
        parse_tphp(frame)


@pytest.mark.parametrize("offset", [-2, -1])
def test_iphp_checksum_mismatch(offset: int) -> None:
    frame = bytearray(EXAMPLE_BDM400)
    frame[offset] ^= 0x01

    with pytest.raises(ProtocolError, match="^checksum mismatch$"):
        parse_iphp(bytes(frame), InverterModel.BDM_400)


@pytest.mark.parametrize("offset", [-2, -1])
def test_tphp_checksum_mismatch(offset: int) -> None:
    frame = bytearray(EXAMPLE_TPHP)
    frame[offset] ^= 0x80

    with pytest.raises(ProtocolError, match="^checksum mismatch$"):
        parse_tphp(bytes(frame))


@pytest.mark.parametrize("offset", range(IPHP_LENGTH))
def test_iphp_every_single_byte_corruption_is_caught(offset: int) -> None:
    original = EXAMPLE_BDM800[offset]
    for value in range(256):
        if value == original:
            continue
        with pytest.raises(ProtocolError):
            parse_iphp(corrupt(EXAMPLE_BDM800, offset, value), InverterModel.BDM_800)


@pytest.mark.parametrize("offset", range(TPHP_LENGTH))
def test_tphp_every_single_byte_corruption_is_caught(offset: int) -> None:
    original = EXAMPLE_TPHP[offset]
    for value in range(256):
        if value == original:
            continue
        with pytest.raises(ProtocolError):
            parse_tphp(corrupt(EXAMPLE_TPHP, offset, value))


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param(IphpFields(length_word=39), id="length-word-39"),
        pytest.param(IphpFields(length_word=62), id="length-word-62"),
        pytest.param(IphpFields(command=b"\x14\x40"), id="command-swapped"),
        pytest.param(IphpFields(command=b"\x40\x15"), id="command-40-15"),
        pytest.param(IphpFields(word13=29), id="word13-29"),
        pytest.param(IphpFields(word13=52), id="word13-52"),
    ],
)
def test_iphp_wrong_fixed_header_field(fields: IphpFields) -> None:
    with pytest.raises(ProtocolError, match="header"):
        parse_iphp(build_iphp(fields), InverterModel.BDM_400)


@pytest.mark.parametrize("command", [b"\x14\x40", b"\x41\x14", b"\x00\x00"])
def test_tphp_wrong_command(command: bytes) -> None:
    with pytest.raises(ProtocolError, match="command"):
        parse_tphp(build_tphp(TphpFields(command=command)))


def test_check_order_length_before_start_byte() -> None:
    with pytest.raises(ProtocolError, match="^payload too short"):
        parse_iphp(b"\x00" * 10, InverterModel.BDM_400)


def test_check_order_start_byte_before_checksums() -> None:
    frame = bytearray(build_iphp(IphpFields(start=0x00)))
    frame[-1] ^= 0xFF

    with pytest.raises(ProtocolError, match="^bad start byte 0x00$"):
        parse_iphp(bytes(frame), InverterModel.BDM_400)


def test_check_order_start_byte_before_header() -> None:
    with pytest.raises(ProtocolError, match="^bad start byte 0x01$"):
        parse_iphp(build_iphp(IphpFields(start=0x01, word13=0)), InverterModel.BDM_400)


def test_check_order_iphp_checksums_before_header() -> None:
    frame = bytearray(build_iphp(IphpFields(length_word=0)))
    frame[-2] ^= 0x01

    with pytest.raises(ProtocolError, match="^checksum mismatch$"):
        parse_iphp(bytes(frame), InverterModel.BDM_400)


def test_check_order_tphp_checksums_before_command() -> None:
    frame = bytearray(build_tphp(TphpFields(command=b"\x00\x00")))
    frame[-1] ^= 0x01

    with pytest.raises(ProtocolError, match="^checksum mismatch$"):
        parse_tphp(bytes(frame))


def test_protocol_error_is_value_error() -> None:
    assert issubclass(ProtocolError, ValueError)


# --------------------------------------------------------------------------------------------------------------------
# Tolerance.
# --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("gateway", "marker"),
    [
        (b"\xff" * 8, b"\xc3" * 4),
        (bytes.fromhex("00000f0f0f0f0000"), b"\xc3" * 4),
        (b"\xff" * 8, b"\xff" * 4),
        (b"\x00" * 8, b"\x00" * 4),
        (bytes(range(1, 9)), bytes.fromhex("deadbeef")),
    ],
)
def test_iphp_unchecked_header_fields_are_tolerated(gateway: bytes, marker: bytes) -> None:
    fields = IphpFields(gateway=gateway, marker=marker, power_raw=12345)
    frame = build_iphp(fields)

    telemetry = parse_iphp(frame, InverterModel.BDM_400)

    assert telemetry.ac_power_w == pytest.approx(123.45)
    assert telemetry.raw[5:13] == gateway
    assert telemetry.raw[15:19] == marker


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param(TphpFields(length_word=63), id="length-word-63"),
        pytest.param(TphpFields(length_word=0), id="length-word-0"),
        pytest.param(TphpFields(word13=0), id="word13-0"),
        pytest.param(TphpFields(word13=28), id="word13-28"),
        pytest.param(TphpFields(gateway=b"\x00" * 8, field15=b"\xc3" * 4), id="gateway-and-field15"),
    ],
)
def test_tphp_unchecked_header_fields_are_tolerated(fields: TphpFields) -> None:
    telemetry = parse_tphp(build_tphp(fields))

    assert telemetry.serial_number == fields.serial


@pytest.mark.parametrize("trailer", [b"\x00", b"garbage", b"\x79" * 100])
def test_iphp_trailing_bytes_ignored(trailer: bytes) -> None:
    telemetry = parse_iphp(EXAMPLE_BDM800 + trailer, InverterModel.BDM_800)

    assert telemetry.raw == EXAMPLE_BDM800
    assert len(telemetry.raw) == IPHP_LENGTH
    assert telemetry.serial_number == 0xCAFEF00D


@pytest.mark.parametrize("trailer", [b"\x00", b"garbage", EXAMPLE_TPHP])
def test_tphp_trailing_bytes_ignored(trailer: bytes) -> None:
    telemetry = parse_tphp(EXAMPLE_TPHP + trailer)

    assert telemetry.raw == EXAMPLE_TPHP
    assert len(telemetry.raw) == TPHP_LENGTH
    assert telemetry.ac_power_w == pytest.approx(99.296875)


def test_accepts_bytearray_and_returns_bytes_raw() -> None:
    telemetry = parse_iphp(bytearray(EXAMPLE_BDM400), InverterModel.BDM_400)

    assert type(telemetry.raw) is bytes
    assert telemetry.raw == EXAMPLE_BDM400


# --------------------------------------------------------------------------------------------------------------------
# parse_upload dispatch.
# --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("model", ALL_MODELS)
def test_parse_upload_iphp_uses_given_model(model: InverterModel) -> None:
    telemetry = parse_upload("/i.php", EXAMPLE_BDM400, model)

    assert telemetry.endpoint is Endpoint.IPHP
    assert telemetry.model is model
    assert telemetry.ac_power_w == pytest.approx(20000 / SPEC_POWER_DIVISOR[model])


@pytest.mark.parametrize("model", ALL_MODELS)
def test_parse_upload_tphp_ignores_given_model(model: InverterModel) -> None:
    telemetry = parse_upload("/t.php", EXAMPLE_TPHP, model)

    assert telemetry.endpoint is Endpoint.TPHP
    assert telemetry.model is InverterModel.BDM_1200_LV
    assert telemetry.ac_power_w == pytest.approx(99.296875)


def test_parse_upload_accepts_endpoint_members() -> None:
    assert parse_upload(Endpoint.TPHP, EXAMPLE_TPHP, InverterModel.BDM_400).endpoint is Endpoint.TPHP


@pytest.mark.parametrize("path", ["/x.php", "", "/", "i.php", "/I.PHP", "/i.php?x=1", "/t.php/"])
def test_parse_upload_unknown_path(path: str) -> None:
    with pytest.raises(ProtocolError, match="not an upload path"):
        parse_upload(path, EXAMPLE_BDM400, InverterModel.BDM_400)


def test_parse_upload_propagates_frame_errors() -> None:
    with pytest.raises(ProtocolError, match="^payload too short: expected 69 bytes, got 45$"):
        parse_upload("/t.php", EXAMPLE_BDM400, InverterModel.BDM_400)


# --------------------------------------------------------------------------------------------------------------------
# is_framed and checksums_valid.
# --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("frame", [EXAMPLE_BDM400, EXAMPLE_BDM800, EXAMPLE_TPHP, *CAPTURE[:3]])
def test_is_framed_valid_frames(frame: bytes) -> None:
    assert is_framed(frame)


@pytest.mark.parametrize(
    "payload",
    [
        seal(b"\x79\x00"),
        seal(b"\x79" + bytes(range(1, 20))),
        seal(b"\x79" + b"\xff" * 100),
        seal(EXAMPLE_TPHP[:-2] + b"\x00\x01"),
    ],
)
def test_is_framed_unknown_layout_with_valid_checksums(payload: bytes) -> None:
    assert is_framed(payload)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"\x79", id="start-byte-only"),
        pytest.param(b"\x79\x00", id="two-bytes"),
        pytest.param(b"\x79\x00\x00", id="three-bytes"),
        pytest.param(seal(b"\x78" + bytes(range(1, 20))), id="wrong-start-byte"),
        pytest.param(build_iphp(IphpFields(start=0x00)), id="iphp-wrong-start-byte"),
        pytest.param(EXAMPLE_BDM400[:-1], id="truncated"),
        pytest.param(EXAMPLE_BDM400 + b"\x00\x00", id="trailing-bytes"),
        pytest.param(corrupt(EXAMPLE_TPHP, 30, 0x00), id="corrupted"),
    ],
)
def test_is_framed_rejects(payload: bytes) -> None:
    assert not is_framed(payload)


@pytest.mark.parametrize("frame", [EXAMPLE_BDM400, EXAMPLE_BDM800, EXAMPLE_TPHP, seal(b"\x79\x00")])
def test_checksums_valid_true(frame: bytes) -> None:
    assert checksums_valid(frame)


def test_checksums_valid_ignores_start_byte() -> None:
    assert checksums_valid(corrupt(EXAMPLE_BDM400, 0, 0x00))


@pytest.mark.parametrize("frame", [b"", b"\x79", b"\x79\x00", b"\x79\x00\x00", b"\x00\x00\x00"])
def test_checksums_valid_false_when_shorter_than_four_bytes(frame: bytes) -> None:
    assert not checksums_valid(frame)


def test_checksums_valid_false_when_only_sum_wrong() -> None:
    frame = bytearray(EXAMPLE_BDM800)
    frame[-2] = (frame[-2] + 1) % 256

    assert not checksums_valid(bytes(frame))


def test_checksums_valid_false_when_only_xor_wrong() -> None:
    frame = bytearray(EXAMPLE_BDM800)
    frame[-1] ^= 0x10

    assert not checksums_valid(bytes(frame))


def test_checksums_valid_false_when_body_changes() -> None:
    assert not checksums_valid(corrupt(EXAMPLE_BDM800, 25, 0x00))


# --------------------------------------------------------------------------------------------------------------------
# format_serial, time_sync_reply.
# --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("serial", "expected"),
    [
        (0xDEADBEEF, "deadbeef"),
        (0x12345678, "12345678"),
        (0xCAFEF00D, "cafef00d"),
        (0x00001234, "00001234"),
        (0, "00000000"),
        (0xFFFFFFFF, "ffffffff"),
    ],
)
def test_format_serial(serial: int, expected: str) -> None:
    assert format_serial(serial) == expected


def test_serial_hex_is_zero_padded() -> None:
    telemetry = parse_iphp(build_iphp(IphpFields(serial=0xAB)), InverterModel.BDM_400)

    assert telemetry.serial_hex == "000000ab"


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 11, 9, 4, 27), "20261211090427"),
        (datetime(2026, 1, 2, 3, 4, 5, 999999), "20260102030405"),
        (datetime(2026, 12, 31, 23, 59, 59), "20261231235959"),
        (datetime(987, 6, 5, 4, 3, 2), "09870605040302"),
    ],
)
def test_time_sync_reply(now: datetime, expected: str) -> None:
    assert time_sync_reply(now) == expected


@pytest.mark.parametrize("tz", [UTC, timezone(timedelta(hours=-5)), timezone(timedelta(hours=9, minutes=30))])
def test_time_sync_reply_uses_wall_clock_without_conversion(tz: timezone) -> None:
    assert time_sync_reply(datetime(2026, 12, 11, 9, 4, 27, tzinfo=tz)) == "20261211090427"


def test_time_sync_reply_is_fourteen_digits() -> None:
    reply = time_sync_reply(datetime(2026, 7, 4, 0, 0, 0))

    assert re.fullmatch(r"\d{14}", reply)


# --------------------------------------------------------------------------------------------------------------------
# InverterModel.
# --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("BDM-400", InverterModel.BDM_400),
        ("bdm400", InverterModel.BDM_400),
        ("BDM 400", InverterModel.BDM_400),
        ("bdm_400", InverterModel.BDM_400),
        ("  Bdm.400  ", InverterModel.BDM_400),
        ("BDM-800", InverterModel.BDM_800),
        ("bdm800", InverterModel.BDM_800),
        ("BDM 800", InverterModel.BDM_800),
        ("B-D-M-8-0-0", InverterModel.BDM_800),
        ("BDM_800", InverterModel.BDM_800),
        ("BDM-1200-LV", InverterModel.BDM_1200_LV),
        ("BDM1200LV", InverterModel.BDM_1200_LV),
        ("bdm1200lv", InverterModel.BDM_1200_LV),
        ("BDM 1200 LV", InverterModel.BDM_1200_LV),
        ("BDM1200", InverterModel.BDM_1200_LV),
        ("bdm-1200", InverterModel.BDM_1200_LV),
    ],
)
def test_from_name_accepts(name: str, expected: InverterModel) -> None:
    assert InverterModel.from_name(name) is expected


@pytest.mark.parametrize("model", ALL_MODELS)
def test_from_name_accepts_own_value_and_member_name(model: InverterModel) -> None:
    assert InverterModel.from_name(model.value) is model
    assert InverterModel.from_name(model.name) is model


@pytest.mark.parametrize(
    "name",
    ["", "BDM-600", "BDM", "400", "800", "BDM-4000", "BDM-1200-HV", "BDM-1200LVX", "BDM-80", "---", "   ", "BDM８00"],
)
def test_from_name_rejects(name: str) -> None:
    assert InverterModel.from_name(name) is None


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        (InverterModel.BDM_400, Endpoint.IPHP),
        (InverterModel.BDM_800, Endpoint.IPHP),
        (InverterModel.BDM_1200_LV, Endpoint.TPHP),
    ],
)
def test_model_endpoint(model: InverterModel, expected: Endpoint) -> None:
    assert model.endpoint is expected


@pytest.mark.parametrize("model", ALL_MODELS)
@pytest.mark.parametrize("raw", [0, 1, 2542, 20000, 30000, 65535])
def test_scale_power_w(model: InverterModel, raw: int) -> None:
    assert model.scale_power_w(raw) == pytest.approx(raw / SPEC_POWER_DIVISOR[model])


@pytest.mark.parametrize("model", ALL_MODELS)
@pytest.mark.parametrize("raw", [0, 1, 19, 1500, 4000, 65535])
def test_scale_energy_wh(model: InverterModel, raw: int) -> None:
    assert model.scale_energy_wh(raw) == pytest.approx(raw * SPEC_WH_PER_COUNT[model])


@pytest.mark.parametrize(
    ("model", "raw", "expected_w"),
    [
        (InverterModel.BDM_400, 20000, 200.0),
        (InverterModel.BDM_800, 20000, 254.6479),
        (InverterModel.BDM_800, 30000, 381.9719),
        (InverterModel.BDM_1200_LV, 2542, 99.296875),
    ],
)
def test_scale_power_w_spec_values(model: InverterModel, raw: int, expected_w: float) -> None:
    assert model.scale_power_w(raw) == pytest.approx(expected_w)


@pytest.mark.parametrize(
    ("model", "raw", "expected_wh"),
    [
        (InverterModel.BDM_400, 1500, 300.0),
        (InverterModel.BDM_800, 1500, 346.2),
        (InverterModel.BDM_800, 4000, 923.2),
        (InverterModel.BDM_1200_LV, 205, 697.0),
    ],
)
def test_scale_energy_wh_spec_values(model: InverterModel, raw: int, expected_wh: float) -> None:
    assert model.scale_energy_wh(raw) == pytest.approx(expected_wh)


def test_bdm800_power_uses_exact_pi() -> None:
    assert InverterModel.BDM_800.scale_power_w(785398) == pytest.approx(785398 / (25 * math.pi), rel=1e-15)
    assert InverterModel.BDM_800.scale_power_w(785398) != pytest.approx(785398 / 78.54, rel=1e-9)


# --------------------------------------------------------------------------------------------------------------------
# Constants and enums.
# --------------------------------------------------------------------------------------------------------------------


def test_constants() -> None:
    assert START_BYTE == 0x79
    assert IPHP_LENGTH == 45
    assert TPHP_LENGTH == 69
    assert BDM1200LV_WH_PER_COUNT == 3.4


def test_enum_values() -> None:
    assert [str(member) for member in Endpoint] == ["/i.php", "/t.php"]
    assert [str(member) for member in InverterModel] == ["BDM-400", "BDM-800", "BDM-1200-LV"]
    assert [str(member) for member in ErrorState] == ["ok", "grid_loss", "anti_islanding_sync", "unknown"]
    assert [str(member) for member in OperatingMode] == [
        "deep_sleep",
        "awake_standby",
        "active_standby",
        "generating",
        "unknown",
    ]


# --------------------------------------------------------------------------------------------------------------------
# Telemetry dataclass.
# --------------------------------------------------------------------------------------------------------------------


def make_minimal_telemetry(**overrides: object) -> Telemetry:
    values: dict[str, object] = {
        "endpoint": Endpoint.IPHP,
        "model": InverterModel.BDM_400,
        "serial_number": 1,
        "status_code": 0,
        "ac_power_w": 0.0,
        "voltage_v": 0.0,
        "ac_frequency_hz": 0.0,
        "temperature_c": 0.0,
        "daily_energy_wh": 0.0,
        "mode_word": 0,
        "raw": b"\x79\xaa\xbb",
    }
    values.update(overrides)
    return Telemetry(**values)  # type: ignore[arg-type]


def test_telemetry_is_frozen() -> None:
    telemetry = parse_iphp(EXAMPLE_BDM400, InverterModel.BDM_400)

    with pytest.raises(dataclasses.FrozenInstanceError):
        telemetry.ac_power_w = 1.0  # type: ignore[misc]


def test_telemetry_uses_slots() -> None:
    telemetry = parse_iphp(EXAMPLE_BDM400, InverterModel.BDM_400)

    assert "__slots__" in Telemetry.__dict__
    assert not hasattr(telemetry, "__dict__")


def test_telemetry_repr_excludes_raw() -> None:
    telemetry = parse_iphp(EXAMPLE_BDM400, InverterModel.BDM_400)
    text = repr(telemetry)

    assert "raw=" not in text
    assert "serial_number=305419896" in text


def test_telemetry_raw_is_last_field_and_excluded_from_repr() -> None:
    last = dataclasses.fields(Telemetry)[-1]

    assert last.name == "raw"
    assert last.repr is False


def test_telemetry_is_keyword_only() -> None:
    with pytest.raises(TypeError):
        Telemetry(Endpoint.IPHP)  # type: ignore[misc]


def test_telemetry_defaults() -> None:
    telemetry = make_minimal_telemetry()

    assert telemetry.dc_current_ch1_a == 0.0
    assert telemetry.dc_current_ch2_a == 0.0
    assert telemetry.dc_current_a == 0.0
    assert telemetry.reactive_power_var == 0.0
    assert telemetry.pv_input_power_w == (0.0, 0.0, 0.0)
    assert telemetry.pv_input_energy_wh == (0.0, 0.0, 0.0)


def test_telemetry_requires_raw() -> None:
    values = dataclasses.asdict(make_minimal_telemetry())
    del values["raw"]

    with pytest.raises(TypeError):
        Telemetry(**values)


def test_telemetry_properties_on_constructed_instance() -> None:
    telemetry = make_minimal_telemetry(
        model=InverterModel.BDM_800, status_code=0x0004, mode_word=0x0105, dc_current_ch1_a=1.5, dc_current_ch2_a=2.25
    )

    assert telemetry.error_state is ErrorState.ANTI_ISLANDING_SYNC
    assert telemetry.operating_mode is OperatingMode.GENERATING
    assert telemetry.dc_current_a == pytest.approx(3.75)
    assert telemetry.serial_hex == "00000001"
