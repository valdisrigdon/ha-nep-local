# Getting Started with NEP Local

NEP microinverters send their telemetry to `http://www.nepviewer.net` every few minutes. NEP Local takes those uploads
in Home Assistant instead. This guide covers installing it and getting the inverters' uploads to Home Assistant.

## Prerequisites

- Home Assistant 2026.12.0 or newer
- An NEP BDM-400, BDM-800 or BDM-1200-LV on the same network as Home Assistant
- A DNS server you can add an override to: Pi-hole, AdGuard Home, your router's DNS, or similar

## Installation

### Via the Marketplace (recommended)

1. Go to **Settings** → **Marketplace**
2. Add this repository as a custom repository: `https://github.com/valdisrigdon/ha-nep-local`, category
   "Integration". The Marketplace asks you to connect a GitHub account for repositories outside its catalog.
3. Open "NEP Local" and click "Download"

A restart is not needed for the first installation; updates and removal ask for one.

### Manual Installation

1. Download `nep_local.zip` from the [latest release](https://github.com/valdisrigdon/ha-nep-local/releases)
2. Unpack it into a new folder `custom_components/nep_local/` in your Home Assistant configuration directory; its
   files are at the root of the archive
3. Restart Home Assistant

## How the uploads reach Home Assistant

The inverter looks up `www.nepviewer.net` and posts each upload to port 80 of the address it gets. Nothing about the
inverter itself is configured; you change the answer it gets and make sure something on Home Assistant takes the
post.

```text
inverter ──DNS: www.nepviewer.net?──▶ your DNS server ──▶ "Home Assistant's address"
inverter ──POST /t.php, port 80──────▶ Home Assistant ──▶ sensors
                                                     └──▶ www.nepviewer.net (optional relay)
```

### 1. Which port takes the uploads

Find the port your Home Assistant web interface uses: it is in the address you open it with, and 8123 when none is
shown with `homeassistant.local:8123`.

| Home Assistant's web interface is on | Listener port | What happens                                                         |
| ------------------------------------ | ------------- | -------------------------------------------------------------------- |
| Port 80 (new installs since 2026.8)  | 0             | Home Assistant's own web server receives the uploads                 |
| Another port, such as 8123           | 80            | The integration opens port 80 itself                                 |
| Another port, and 80 is taken        | e.g. 7676     | The integration listens on 7676; your router redirects port 80 to it |

The setup form suggests 0 or 80 by itself. It refuses Home Assistant's own port and a port another program holds.

For the last case, add a destination NAT (port forwarding) rule on your router: TCP from the inverters' addresses to
Home Assistant's address, port 80, translated to Home Assistant's address, port 7676.

### 2. Point the inverters at Home Assistant

Add a DNS override that answers `www.nepviewer.net` with Home Assistant's IP address, **for the inverters only**.
Home Assistant itself has to keep resolving the real cloud if you want the uploads relayed to it.

**Pi-hole**

1. In **Group Management** → **Groups**, add a group, for example `nep-inverters`.
2. In **Clients**, add each inverter by its IP address (give the inverters fixed addresses in your DHCP server), and
   make it a member of `nep-inverters` only.
3. In **Domains**, add a regex deny rule, assigned to the `nep-inverters` group only, with your Home Assistant's
   address after `reply=`:

   ```text
   ^www\.nepviewer\.net$;reply=192.168.1.231
   ```

   The `;reply=` extension answers with that address instead of blocking the name.

**Other DNS servers**

Any per-client override does the same. If yours can only override a name for everyone, Home Assistant resolves
`www.nepviewer.net` to itself as well: leave relaying off, or enter the cloud's public address as the **NEP cloud
address** in the integration's options. Find that address from a public resolver:

```bash
nslookup www.nepviewer.net 1.1.1.1
```

The inverter only looks the name up again after a while, or when it restarts. Switching the inverter's AC breaker off
for a minute and on again is the quickest way to make it pick up the new answer.

## Add the integration

1. Go to **Settings** → **Devices & Services**
2. Click **+ Add Integration**
3. Search for "NEP Local" and fill in the form:

   - **Model uploading to /i.php:** BDM-400 or BDM-800. A BDM-1200-LV uploads to `/t.php` and needs nothing here.
   - **Listener port:** from the table above.
   - **Relay uploads to the NEP cloud:** on, to keep the NEP app showing your production.
   - **NEP cloud address:** keep `www.nepviewer.net` unless Home Assistant's DNS points it at Home Assistant.

## What gets created

Nothing, until the first upload arrives. Each inverter then appears as a device named `NEP <model> <serial>`, with
its sensors. A BDM-1200-LV reports every 5 minutes and a BDM-400 or BDM-800 every 10, so the first device appears
within that time once the DNS override is in place, and only while the inverter is producing.

## Check that it works

- **Settings** → **Devices & Services** → **NEP Local** lists a device per inverter.
- **Download diagnostics** from the integration's 3 dots menu: `uploads.accepted` counts the uploads received.
- With relaying on, the NEP app keeps updating.

## Next steps

- [Configuration Reference](./CONFIGURATION.md): every option and every sensor
- [Examples](./EXAMPLES.md): the Energy dashboard, automations and dashboard cards
