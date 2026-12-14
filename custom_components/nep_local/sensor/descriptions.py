"""
Sensor descriptions for nep_local, by upload format.

The two formats carry different fields: /i.php (BDM-400, BDM-800) reports DC input currents and a mode byte, /t.php
(BDM-1200-LV) reports power and energy per PV input. Values the decoder only reconstructs or whose meaning is
uncertain are diagnostic and disabled by default; see the field docstrings in api/protocol.py.

Each description also says what the sensor shows while the inverter is not reporting, every night (WhenQuiet in
entity.py): power reads 0, the energy counters keep the day's total until midnight, the rest go unavailable.

Not exposed: the DC voltage, DC power and efficiency the old MQTT gateway reported. The inverter does not report
them; they were computed from AC power and DC current under an assumed 96 % efficiency, so the efficiency always
read 96 % and the other two only restated the AC power.
"""

from custom_components.nep_local.api import Endpoint, ErrorState, OperatingMode
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfReactivePower,
    UnitOfTemperature,
)

from .entity import NepLocalSensorEntityDescription, WhenQuiet

COMMON: tuple[NepLocalSensorEntityDescription, ...] = (
    NepLocalSensorEntityDescription(
        key="ac_power",
        translation_key="ac_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda telemetry: telemetry.ac_power_w,
        when_quiet=WhenQuiet.ZERO,
    ),
    NepLocalSensorEntityDescription(
        key="daily_energy",
        translation_key="daily_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        # Back to 0 at midnight; Home Assistant reads any drop of a total_increasing sensor as a new count.
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
        value_fn=lambda telemetry: telemetry.daily_energy_wh,
        when_quiet=WhenQuiet.DAY_TOTAL,
    ),
    NepLocalSensorEntityDescription(
        key="temperature",
        translation_key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=1,
        value_fn=lambda telemetry: telemetry.temperature_c,
    ),
    NepLocalSensorEntityDescription(
        key="ac_frequency",
        translation_key="ac_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=2,
        value_fn=lambda telemetry: telemetry.ac_frequency_hz,
    ),
    NepLocalSensorEntityDescription(
        key="error_state",
        translation_key="error_state",
        device_class=SensorDeviceClass.ENUM,
        options=[str(state) for state in ErrorState],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda telemetry: telemetry.error_state,
    ),
    NepLocalSensorEntityDescription(
        key="internal_voltage",
        translation_key="internal_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        suggested_display_precision=1,
        value_fn=lambda telemetry: telemetry.voltage_v,
    ),
)

IPHP: tuple[NepLocalSensorEntityDescription, ...] = (
    NepLocalSensorEntityDescription(
        key="dc_current",
        translation_key="dc_current",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda telemetry: telemetry.dc_current_a,
    ),
    *(
        NepLocalSensorEntityDescription(
            key=f"dc_current_ch{channel}",
            translation_key="dc_current_channel",
            translation_placeholders={"channel": str(channel)},
            device_class=SensorDeviceClass.CURRENT,
            native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
            state_class=SensorStateClass.MEASUREMENT,
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
            suggested_display_precision=1,
            value_fn=value_fn,
        )
        for channel, value_fn in (
            (1, lambda telemetry: telemetry.dc_current_ch1_a),
            (2, lambda telemetry: telemetry.dc_current_ch2_a),
        )
    ),
    NepLocalSensorEntityDescription(
        key="operating_mode",
        translation_key="operating_mode",
        device_class=SensorDeviceClass.ENUM,
        options=[str(mode) for mode in OperatingMode],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda telemetry: telemetry.operating_mode,
    ),
    NepLocalSensorEntityDescription(
        key="reactive_power",
        translation_key="reactive_power",
        device_class=SensorDeviceClass.REACTIVE_POWER,
        native_unit_of_measurement=UnitOfReactivePower.VOLT_AMPERE_REACTIVE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        suggested_display_precision=0,
        value_fn=lambda telemetry: telemetry.reactive_power_var,
    ),
)

TPHP: tuple[NepLocalSensorEntityDescription, ...] = tuple(
    description
    for index in range(3)
    for description in (
        NepLocalSensorEntityDescription(
            key=f"pv{index + 1}_power",
            translation_key="pv_power",
            translation_placeholders={"input": str(index + 1)},
            device_class=SensorDeviceClass.POWER,
            native_unit_of_measurement=UnitOfPower.WATT,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=0,
            value_fn=lambda telemetry, index=index: telemetry.pv_input_power_w[index],
            when_quiet=WhenQuiet.ZERO,
        ),
        NepLocalSensorEntityDescription(
            key=f"pv{index + 1}_energy",
            translation_key="pv_energy",
            translation_placeholders={"input": str(index + 1)},
            device_class=SensorDeviceClass.ENERGY,
            native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
            state_class=SensorStateClass.TOTAL_INCREASING,
            suggested_display_precision=0,
            value_fn=lambda telemetry, index=index: telemetry.pv_input_energy_wh[index],
            when_quiet=WhenQuiet.DAY_TOTAL,
        ),
    )
)

BY_ENDPOINT: dict[Endpoint, tuple[NepLocalSensorEntityDescription, ...]] = {
    Endpoint.IPHP: (*COMMON, *IPHP),
    Endpoint.TPHP: (*COMMON, *TPHP),
}
