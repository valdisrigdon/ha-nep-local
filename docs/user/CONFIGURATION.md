# Configuration Reference

All settings are made in the UI. NEP Local has one entry, which receives the uploads of every inverter.

## Options

Set during setup, changed later with **Settings** → **Devices & Services** → **NEP Local** → **Configure**. Saving
reloads the integration.

| Option                                | Default                    | Description                                                                                                                                                                                                                        |
| ------------------------------------- | -------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Model uploading to /i.php             | BDM-400                    | The BDM-400 and BDM-800 send the same format with different scales; this picks the scales for every `/i.php` inverter. A BDM-800 decoded as a BDM-400 reads about 21 % low on power and 13 % low on energy.                        |
| Listener port                         | 0 or 80, whichever applies | A port for the integration's own listener, or 0 for none. Not needed when Home Assistant's web server is on port 80. See [Getting Started](./GETTING_STARTED.md#1-which-port-takes-the-uploads).                                   |
| Relay uploads to the NEP cloud        | Off                        | Also send each upload, unchanged, to the NEP cloud. The inverter never waits for the cloud: it gets its answer from Home Assistant either way.                                                                                     |
| NEP cloud address                     | `www.nepviewer.net`        | Where relayed uploads go. A name that resolves to an address in your own network is refused, as it would send uploads back to Home Assistant; enter the cloud's public IP address instead when Home Assistant's DNS is overridden. |
| Listen for a BDNZ-WIFI export limiter | Off                        | Receive the reading an NEP BDNZ-WIFI export limiter broadcasts on UDP port 8900 and add the limiter as a device. Nothing needs to be redirected, but Home Assistant must be on the same network (VLAN) as the limiter.             |

Changing the model renames nothing: entity IDs and history stay. Values recorded before the change keep the old scale.

## Sensors

Each inverter is a device, identified by the serial number in its uploads. Entity IDs follow the device name, for
example `sensor.nep_bdm_1200_lv_deadbeef_power`.

### Every model

| Sensor           | Unit | Category   | Description                                                                                                                                                      |
| ---------------- | ---- | ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Power            | W    |            | AC output power                                                                                                                                                  |
| Energy today     | Wh   |            | Energy produced today. Keeps the day's total after sunset and returns to 0 at midnight; the Energy dashboard counts each day correctly.                          |
| Temperature      | °C   | Diagnostic | The inverter's internal (DSP) temperature                                                                                                                        |
| Grid frequency   | Hz   | Diagnostic | Counted against the inverter's own clock, which can read a few tenths of a percent low                                                                           |
| Grid status      |      | Diagnostic | OK, grid lost, reconnecting to the grid, or unknown                                                                                                              |
| Last upload      |      | Diagnostic | When the inverter's latest upload reached Home Assistant. Stays available at night and keeps its time across restarts; unknown for an inverter never heard from. |
| Internal voltage | V    | Diagnostic | **Disabled by default.** An internal voltage, not the grid's: on the BDM-800 it rests at half the grid's peak voltage when idle and falls as output rises.       |

### BDM-1200-LV (`/t.php`)

| Sensor                    | Unit | Description                                                 |
| ------------------------- | ---- | ----------------------------------------------------------- |
| PV input 1-3 power        | W    | The AC power from each PV input; the three add up to Power  |
| PV input 1-3 energy today | Wh   | Each input's energy today; the three add up to Energy today |

The energy counters advance in steps of 3.4 Wh. That scale is provisional: it was fitted to a 3-hour capture. If the
NEP app's daily total differs, please open an issue with both numbers.

### BDM-400 and BDM-800 (`/i.php`)

| Sensor                     | Unit | Category   | Description                                                                                                                                |
| -------------------------- | ---- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| DC current                 | A    |            | Total DC input current                                                                                                                     |
| Operating mode             |      | Diagnostic | Deep sleep, awake standby, active standby or generating                                                                                    |
| DC current channel 1 and 2 | A    | Diagnostic | **Disabled by default.** The BDM-800's two inputs; which byte is which input has not been confirmed. Channel 1 is always 0 on the BDM-400. |
| Reactive power             | var  | Diagnostic | **Disabled by default.** Reported where reactive power was expected, but it does not behave like it.                                       |

### BDNZ-WIFI export limiter

With **Listen for a BDNZ-WIFI export limiter** on, each limiter becomes a device named `NEP BDNZ-WIFI <id>` with its
first broadcast. A BDM-1200-LV reports which limiter it belongs to, and its device page shows it as connected via
that limiter, within a minute of both being known.

| Sensor       | Description                                                                                                                                                                                                                                                                                        |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Export limit | The value the limiter broadcasts to its inverters, averaged over each minute. It has no unit: it rises with your household's consumption, by about 170 for 1,000 W, up to a ceiling of 1,600, but it is not watts. It is probably the output limit the inverters are given; that is not confirmed. |
| Online       | On while the limiter broadcasts (diagnostic). Checked once a minute; off after 10 seconds without a broadcast.                                                                                                                                                                                     |

The limiter broadcasts about every 1.8 seconds. Every broadcast is received, but the sensors change at most once a
minute, so the recorder stores about 1,000 states a day rather than 8,000. Export limit is unavailable while the
limiter is offline.

### At night

Inverters stop uploading at night. Once an inverter has missed about three uploads (after 15 minutes for the
BDM-1200-LV and 50 for the others), its sensors show:

| Sensors                                                                | While the inverter is quiet                                          |
| ---------------------------------------------------------------------- | -------------------------------------------------------------------- |
| Power, PV input power                                                  | 0 W                                                                  |
| Energy today, PV input energy today                                    | The day's total until midnight in Home Assistant's time zone, then 0 |
| Last upload                                                            | When the latest upload arrived                                       |
| Temperature, frequency, grid status, DC current and the other readings | Unavailable                                                          |

The same applies before an inverter's first upload after a restart. Energy today is kept across a restart on the
same day; after a restart past midnight it starts at 0.

The integration does not guess whether it is night: the inverter starts and stops on the light reaching its panels,
not on the sun, and a dark winter day can keep it silent for hours. **Last upload** is what tells a quiet night
apart from a problem.

## Repairs

**Relayed uploads would come back to Home Assistant** appears when Home Assistant itself resolves the NEP cloud's name
to an address in your network. No upload is relayed until it is fixed: limit the DNS override to the inverters, or
enter the cloud's public IP address as the NEP cloud address. The issue clears with the next successful relay, or
when relaying is turned off.

## Diagnostic Data

**Settings** → **Devices & Services** → **NEP Local** → 3 dots menu → **Download diagnostics** gives:

- the options, Home Assistant's web server port and the listener's port
- counts of accepted and rejected uploads and of relayed and failed relays, with the last error of each
- each inverter's latest upload, decoded and as raw hex
- with the BDNZ-WIFI option on, the UDP port, counts of accepted and rejected broadcasts, and each limiter's latest
  reading

The serial number and the BDNZ-WIFI limiter's ID are masked to their first and last two digits and blanked out of
the raw hex. The file is safe to attach to an issue.

## Troubleshooting

### The entry is waiting to retry

With a listener port set, the entry retries while another program holds the port; its error names the port. Free the
port, or choose another one in the options and redirect port 80 to it on your router.

With the BDNZ-WIFI option on, the entry also retries while another program holds UDP port 8900. The setup and
options forms check the port first and refuse the option while it is taken.

### No device appears

Look at `uploads.accepted` in the diagnostics. If it is 0, the uploads are not reaching Home Assistant: check the DNS
override in your DNS server's query log, and check the port (see [Getting Started](./GETTING_STARTED.md)). If
`uploads.rejected` grows instead, the uploads arrive but do not decode; please open an issue with the diagnostics.

For a BDNZ-WIFI limiter, look at `bdnz.broadcasts.accepted`. If it is 0, the broadcasts are not reaching Home
Assistant: they stay within the limiter's network segment, so Home Assistant must be on the same network or VLAN, and
a Wi-Fi setting that filters broadcasts can stop them.

## Related Documentation

- [Getting Started](./GETTING_STARTED.md): installation and getting the uploads to Home Assistant
- [Examples](./EXAMPLES.md): the Energy dashboard, automations and dashboard cards
