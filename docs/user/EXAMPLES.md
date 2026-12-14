# Examples

The entity IDs below use an example BDM-1200-LV, `sensor.nep_bdm_1200_lv_deadbeef_*`. Replace `deadbeef` with your
inverter's serial number, and the model part for other models.

## Energy Dashboard

1. Go to **Settings** → **Dashboards** → **Energy**
2. Under **Solar panels**, click **Add solar production**
3. Pick **NEP BDM-1200-LV deadbeef Energy today**

The sensor counts up through the day, keeps the total in the evening and returns to 0 at midnight; the Energy
dashboard reads that drop as a new count and adds up the days correctly. With several inverters, add each one's **Energy today**.

## Automations

### Notify when the grid is lost

```yaml
automation:
  - alias: "Inverter lost the grid"
    triggers:
      - trigger: state
        entity_id: sensor.nep_bdm_1200_lv_deadbeef_grid_status
        to: "grid_loss"
    actions:
      - action: notify.notify
        data:
          message: "The solar inverter reports a grid loss."
```

The states are `ok`, `grid_loss`, `anti_islanding_sync` and `unknown`; the UI shows them translated.

### Notify when the inverter stops reporting during the day

At night the inverter stops reporting by design. In daylight, an inverter that has not reported for a while usually
means a DNS or network change. **Last upload** keeps the time of its latest upload, so the check compares it with
the clock. It fires once when the inverter goes quiet during the day, and once in the morning if it never came back:

```yaml
automation:
  - alias: "Inverter silent in daylight"
    triggers:
      - trigger: template
        value_template: >-
          {{ now() - as_datetime(states('sensor.nep_bdm_1200_lv_deadbeef_last_upload'), now())
             > timedelta(minutes=30) }}
      - trigger: sun
        event: sunrise
        offset: "02:00:00"
    conditions:
      - condition: template
        value_template: >-
          {{ now() - as_datetime(states('sensor.nep_bdm_1200_lv_deadbeef_last_upload'), now())
             > timedelta(minutes=30) }}
      - condition: sun
        after: sunrise
        after_offset: "02:00:00"
        before: sunset
        before_offset: "-02:00:00"
    actions:
      - action: notify.notify
        data:
          message: >-
            The solar inverter last reported
            {{ relative_time(as_datetime(states('sensor.nep_bdm_1200_lv_deadbeef_last_upload'))) }} ago.
```

### Notify when a BDM-800 runs hot

The BDM-800 throttles its output at about 57 °C internal temperature. If it does so every summer afternoon, its
mounting or airflow is the first thing to check.

```yaml
automation:
  - alias: "Inverter running hot"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.nep_bdm_800_cafef00d_temperature
        above: 56
        for: "00:10:00"
    actions:
      - action: notify.notify
        data:
          message: "The inverter is at {{ states('sensor.nep_bdm_800_cafef00d_temperature') }} °C and may be throttling."
```

## Dashboard Cards

### Production today

```yaml
type: entities
title: Solar
entities:
  - entity: sensor.nep_bdm_1200_lv_deadbeef_power
  - entity: sensor.nep_bdm_1200_lv_deadbeef_energy_today
  - entity: sensor.nep_bdm_1200_lv_deadbeef_temperature
```

### Power per PV input

```yaml
type: history-graph
title: PV inputs
hours_to_show: 12
entities:
  - entity: sensor.nep_bdm_1200_lv_deadbeef_pv_input_1_power
  - entity: sensor.nep_bdm_1200_lv_deadbeef_pv_input_2_power
  - entity: sensor.nep_bdm_1200_lv_deadbeef_pv_input_3_power
```

A panel that is shaded, dirty or failing shows up as an input that falls behind the others.

## Related Documentation

- [Getting Started](./GETTING_STARTED.md): installation and getting the uploads to Home Assistant
- [Configuration Reference](./CONFIGURATION.md): every option and every sensor
