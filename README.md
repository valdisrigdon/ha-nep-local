# NEP Local

<!-- ha-marketplace:exclude-start -->

[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![License][license-shield]](LICENSE)

![Project Maintenance][maintenance-shield]
[![Checks][checks-shield]][checks]

<!-- ha-marketplace:exclude-end -->

<!--
Uncomment and customize these badges if you want to use them:

[![BuyMeCoffee][buymecoffeebadge]][buymecoffee]
[![Discord][discord-shield]][discord]
-->

<!-- ha-marketplace:exclude-start -->

**✨ Develop in the cloud:** Want to contribute or customize this integration? Open it directly in GitHub Codespaces - no local setup required!

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/valdisrigdon/ha-nep-local?quickstart=1)

<!-- ha-marketplace:exclude-end -->

## ✨ Features

NEP microinverters upload their telemetry to the NEP cloud, `www.nepviewer.net`, over plain HTTP. Point that name at
Home Assistant for the inverters, and NEP Local receives the uploads itself: no cloud account, no polling, no MQTT
broker, and no add-on.

- **Local push**: each upload updates the sensors the moment it arrives, every 5 minutes (BDM-1200-LV) or 10 minutes
  (BDM-400, BDM-800)
- **Every inverter is found by itself**: one entry receives the uploads of all of them, and each becomes a device with
  its first upload
- **The NEP app keeps working if you want it to**: uploads can be relayed to the NEP cloud unchanged
- **Keeps the inverter's clock set**: every upload is answered with Home Assistant's local time, as the cloud would
- **BDNZ-WIFI export limiter, optionally**: its broadcast on your network becomes an export limit sensor, with no
  redirection needed

| Model       | Upload   | Sensors                                                                                    |
| ----------- | -------- | ------------------------------------------------------------------------------------------ |
| BDM-1200-LV | `/t.php` | Power and energy today, in total and for each of the 3 PV inputs                           |
| BDM-800     | `/i.php` | Power, energy today, DC current and operating mode                                         |
| BDM-400     | `/i.php` | Power, energy today, DC current and operating mode                                         |
| All         |          | Temperature, grid frequency and grid status (diagnostic); a few uncertain values, disabled |

The field map and the calibration of every scale come from the reverse engineering published by
[nep-local-gw](https://github.com/valdisrigdon/nep-local-gw), the Rust gateway this integration replaces. The decoder
itself is an independent, clean-room implementation of those findings; see the License section. The
BDM-1200-LV energy scale (3.4 Wh per count) is provisional: it was fitted to a 3-hour capture and has not yet been
checked against the NEP app's daily total.

## 🚀 Quick Start

### Step 1: Install the Integration

**Prerequisites:** Home Assistant 2026.12 or newer, which has the Marketplace built in (**Settings** → **Marketplace**).

In the Marketplace, open this repository and select **Download**. It loads right away, without a restart.

<!-- ha-marketplace:exclude-start -->

Click the button below to open this repository in the Marketplace:

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=valdisrigdon&repository=ha-nep-local&category=integration)

<details>
<summary><strong>Manual Installation (Advanced)</strong></summary>

If you prefer not to use the Marketplace:

1. Download `nep_local.zip` from the [latest release][releases]
2. Unpack it into a new folder `custom_components/nep_local/` in your Home Assistant configuration directory; its files are at the root of the archive
3. Restart Home Assistant

</details>
<!-- ha-marketplace:exclude-end -->

### Step 2: Add the Integration

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=nep_local)

Or go to **Settings** → **Devices & Services** → **+ Add Integration** and search for "NEP Local". The form asks:

| Field                                 | What to enter                                                                                      |
| ------------------------------------- | -------------------------------------------------------------------------------------------------- |
| Model uploading to /i.php             | BDM-400 or BDM-800. The BDM-1200-LV uploads to `/t.php` and is recognised without this.            |
| Listener port                         | 0 when Home Assistant serves port 80 (the form suggests it); otherwise 80. See Step 3.             |
| Relay uploads to the NEP cloud        | On to keep the NEP app up to date as well.                                                         |
| NEP cloud address                     | Keep `www.nepviewer.net`, unless Home Assistant's own DNS also points that name at Home Assistant. |
| Listen for a BDNZ-WIFI export limiter | On if you have an NEP BDNZ-WIFI on the same network as Home Assistant.                             |

### Step 3: Send the Uploads to Home Assistant

The inverter posts to port 80 of whatever `www.nepviewer.net` resolves to. Two things have to be true:

1. **The inverter resolves `www.nepviewer.net` to Home Assistant.** Add a DNS override on your router or DNS server,
   for the inverters only (see below).
2. **Something answers on port 80 of Home Assistant**:
   - **Home Assistant's own web server serves port 80**, the default for a new Home Assistant OS installation since
     2026.8: it receives the uploads directly. Set the listener port to 0.
   - **It serves another port, such as 8123**: set the listener port to 80, and the integration listens there itself.
   - **Port 80 is taken by something else** (a reverse proxy, another app): set the listener port to a free one, such
     as 7676, and add a destination NAT rule on your router that sends the inverters' TCP traffic for port 80 to that
     port of Home Assistant.

**Keep the override to the inverters.** If Home Assistant resolves `www.nepviewer.net` to itself too, relaying would
send every upload back to Home Assistant. The integration refuses to and raises a repair issue; either scope the
override to the inverters or enter the cloud's public IP address as the NEP cloud address.

<details>
<summary><strong>Pi-hole: an override for the inverters only</strong></summary>

1. In **Group Management** → **Groups**, add a group, for example `nep-inverters`.
2. In **Clients**, add each inverter by its IP address, and make it a member of `nep-inverters` only.
3. In **Domains**, add a regex deny rule for the `nep-inverters` group, with your Home Assistant's address:

   ```text
   ^www\.nepviewer\.net$;reply=192.168.1.231
   ```

The `;reply=` extension answers with that address instead of blocking. Every other client, Home Assistant included,
still resolves the real cloud.

</details>

## Available Entities

Each inverter is a device named `NEP <model> <serial>`, for example `NEP BDM-1200-LV deadbeef`.

| Entity                     | Models      | Notes                                                                                 |
| -------------------------- | ----------- | ------------------------------------------------------------------------------------- |
| Power                      | all         | AC output, W                                                                          |
| Energy today               | all         | Wh; keeps the day's total overnight, 0 from midnight. Use it in the Energy dashboard. |
| PV input 1-3 power         | BDM-1200-LV | Each input's share of the AC output; the three add up to Power                        |
| PV input 1-3 energy today  | BDM-1200-LV | Each input's share of Energy today                                                    |
| DC current                 | /i.php      | Total DC input current                                                                |
| Operating mode             | /i.php      | Deep sleep, standby or generating (diagnostic)                                        |
| Temperature                | all         | Internal (DSP) temperature (diagnostic). The BDM-800 throttles itself at about 57 °C. |
| Grid frequency             | all         | Diagnostic                                                                            |
| Grid status                | all         | OK, grid lost, or reconnecting (diagnostic)                                           |
| Last upload                | all         | When the latest upload arrived (diagnostic); stays available at night                 |
| Internal voltage           | all         | Disabled by default: an internal value, **not** grid voltage                          |
| DC current channel 1 and 2 | /i.php      | Disabled by default: which byte is which channel is not confirmed                     |
| Reactive power             | /i.php      | Disabled by default: almost certainly not reactive power                              |

A BDNZ-WIFI export limiter, with its option on, is a device named `NEP BDNZ-WIFI <id>` with two entities: **Export
limit**, the unitless value it broadcasts to the inverters, averaged over each minute, and **Online** (diagnostic). A
BDM-1200-LV shows as connected via its limiter. See [Configuration](docs/user/CONFIGURATION.md#bdnz-wifi-export-limiter).

Once an inverter misses about three uploads (15 minutes for the BDM-1200-LV, 50 for the others), which is normal at
night, its sensors show what is true of a sleeping inverter: **Power** reads 0 W, **Energy today** keeps the day's
total until midnight and then reads 0, and the diagnostic readings go unavailable. **Last upload** always shows when
the inverter was last heard from, which tells a quiet night apart from a problem. All of this carries over a restart.

## Configuration Options

**Settings** → **Devices & Services** → **NEP Local** → **Configure** changes the answers from setup; the integration
reloads with them.

## Troubleshooting

### Nothing arrives

1. Download the diagnostics (below) and look at `uploads`: `accepted` and `rejected` count what reached Home Assistant.
2. Check that the inverter resolves `www.nepviewer.net` to Home Assistant: your DNS server's query log shows the
   inverter's lookups and the answer it got.
3. With a listener, check the entry loaded: a port that is taken leaves it retrying, with the port in its error.

### Switching from nep-local-gw

The MQTT gateway and this integration name their entities differently. Remove the gateway's MQTT devices, stop the
gateway or its app, and use the new **Energy today** sensor in the Energy dashboard. The DC voltage, DC power and
efficiency sensors of the gateway are gone: the inverter does not report them, and the gateway computed them from AC
power under an assumed 96 % efficiency.

### Enable Debug Logging

<details>
<summary><strong>Debug logging configuration</strong></summary>

```yaml
logger:
  default: info
  logs:
    custom_components.nep_local: debug
```

Each upload is then logged with its power and energy, and an upload that does not decode with its raw bytes.

</details>

<details>
<summary><strong>Download diagnostics</strong></summary>

1. Go to **Settings** → **Devices & Services** → **NEP Local**
2. Open the **3 dots menu** and select **Download diagnostics**

The file holds each inverter's latest upload, decoded and as raw hex, with the serial number masked. Attach it to an
issue about a value that looks wrong.

</details>

<!-- ha-marketplace:exclude-start -->

## 🤝 Contributing

Contributions are welcome! Please open an issue or pull request if you have suggestions or improvements.

You have three options to set up a development environment — expand below for full details.

<details>
<summary><strong>Development Setup</strong></summary>

Options 1 and 2 provide the same fully-configured dev container with Home Assistant, Python 3.14, Node.js LTS, and all necessary tools; they differ only in where it runs. Option 3 sets up the checkout without a container.

### Option 1: GitHub Codespaces (Recommended) ☁️

Develop directly in your browser without installing anything locally!

1. Click the green **"Code"** button in this repository
2. Switch to the **"Codespaces"** tab
3. Click **"Create codespace on main"**
4. **Wait for setup** (2-3 minutes first time) — everything installs automatically
5. **Create a branch** before you change anything, because the codespace starts on `main`: `git switch -c fix/short-description`

> [!TIP]
> Codespaces gives you **60 hours/month free** for personal accounts. When you start Home Assistant (`script/develop`), port 8123 forwards automatically.

### Option 2: Local Development with VS Code 💻

#### Prerequisites

You'll need these installed locally:

- **A Docker-compatible container engine** — see options by platform:

  | Option                                                                                                                   | 🍎 macOS | 🐧 Linux | 🪟 Windows | Notes                                                                                                                                                                                                                                     |
  | ------------------------------------------------------------------------------------------------------------------------ | :------: | :------: | :--------: | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
  | [Docker Desktop](https://www.docker.com/products/docker-desktop/)                                                        |    ✅    |    ✅    |     ✅     | **Easiest starting point for all platforms.** GUI-based, well-documented, one installer. Uses WSL2 as default backend on Windows (Hyper-V also available). Installation requires admin rights; daily use does not. Free for personal use. |
  | [OrbStack](https://orbstack.dev/) ⭐                                                                                     |    ✅    |    —     |     —      | **Recommended for macOS** once Docker Desktop feels slow. Starts in ~2s, much lighter on RAM/CPU, full Docker API compatibility. Free for personal use.                                                                                   |
  | [Docker CE](https://docs.docker.com/engine/install/) (native) ⭐                                                         |    —     |    ✅    |     —      | **Recommended for Linux.** Install directly via your package manager — no VM, no GUI, no overhead. Free.                                                                                                                                  |
  | [WSL2](https://learn.microsoft.com/windows/wsl/install) + [Docker CE](https://docs.docker.com/engine/install/ubuntu/) ⭐ |    —     |    —     |     ✅     | **Recommended for Windows** once you're comfortable with WSL2. Docker runs natively inside WSL2 — no GUI overhead. Requires one-time WSL2 setup. Free.                                                                                    |
  | [Rancher Desktop](https://rancherdesktop.io/)                                                                            |    ✅    |    ✅    |     ✅     | Open source by SUSE. GUI-based, uses WSL2 on Windows. Good alternative to Docker Desktop. Free.                                                                                                                                           |
  | [Colima](https://github.com/abiosoft/colima)                                                                             |    ✅    |    ✅    |     —      | CLI-only, very lightweight. Good for terminal-focused workflows. Free.                                                                                                                                                                    |

- **VS Code** with the [Dev Containers extension](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers)
- **Git** — macOS and Linux usually have it already; see below if not, or to get a newer version:
  - **🍎 macOS:** The system Git (`xcode-select --install`) works fine. Recommended: `brew install git` ([Homebrew](https://brew.sh/)) for a current version.
  - **🐧 Linux:** Usually pre-installed. If not: `sudo apt install git` (or your distro's equivalent).
  - **🪟 Windows + WSL2 ⭐:** Install Git _inside WSL2_ with `sudo apt install git`. Git on Windows itself is not needed — VS Code clones and operates entirely within WSL2.
  - **🪟 Windows + Docker Desktop:** Install via `winget install Git.Git` or download [Git for Windows](https://git-scm.com/download/win).
- **Hardware** — the devcontainer runs a full Home Assistant instance including Python tooling:

  |          | Minimum    | Recommended                           |
  | -------- | ---------- | ------------------------------------- |
  | **RAM**  | 8 GB       | 16 GB or more                         |
  | **CPU**  | 4 cores    | 8 cores or more                       |
  | **Disk** | 10 GB free | 20 GB free (SSD strongly recommended) |

> [!TIP]
> **Not sure which Docker option to pick?** Start with [Docker Desktop](https://www.docker.com/products/docker-desktop/) — it works on all platforms, has a GUI, and needs no extra setup. The ⭐ options are faster alternatives once you're comfortable. macOS and Linux offer the best devcontainer experience — containers run with no extra VM layer and file I/O is fast. Windows works well too; this integration uses named container volumes (files live inside WSL2, not on the Windows drive) to keep performance acceptable.

> [!NOTE]
> **New to Dev Containers?** See the [VS Code Dev Containers documentation](https://code.visualstudio.com/docs/devcontainers/containers#_system-requirements) for system requirements and how to install the extension. **Once the extension is installed, you're done** — this repository already ships a complete devcontainer configuration. You don't need to follow the rest of the VS Code guide; the setup steps below are all that's needed.

#### Setup Steps

1. **Clone in a Dev Container:**

   **🍎 macOS / 🐧 Linux:** Clone the repository and open the folder in VS Code → click **"Reopen in Container"** when prompted (or `F1` → **"Dev Containers: Reopen in Container"**).

   **🪟 Windows:** In VS Code, press `F1` → **"Dev Containers: Clone Repository in Named Container Volume..."** and enter the repository URL. This keeps files inside WSL2 for best I/O performance.

2. Wait for the container to build (2-3 minutes first time)

3. **Create a branch** for your change: `git switch -c fix/short-description`

4. **Start developing**:

   ```bash
   script/develop  # Home Assistant runs at http://localhost:8123
   ```

### Option 3: Without a Dev Container 🧑‍💻

Claude Code, Codex, OpenCode or GitHub Copilot can work on the repository directly — on your machine or in their
cloud environments. When a session starts, the agent's hook prepares the checkout: in a Claude Code cloud session it
installs everything by itself, and Codex cloud picks up the install command from `AGENTS.md`. Nothing has to be
configured in the cloud environment.

On your own machine, the scripts need bash 4.4 or newer (on macOS: `brew install bash`). Install
[mise](https://mise.jdx.dev/getting-started.html), which provides [uv](https://docs.astral.sh/uv/) and the other tools in
their pinned versions; without mise you have to install them yourself, and the setup stops when uv is missing. Then run:

```bash
script/setup/bootstrap  # Python, the tools from mise.toml, Home Assistant and the test dependencies
script/develop          # Home Assistant runs at http://localhost:8123
```

</details>
<!-- ha-marketplace:exclude-end -->

---

## 🤖 AI-Assisted Development

> [!NOTE]
> **Transparency Notice:** This integration was developed with assistance from AI coding agents (GitHub Copilot,
> Claude, and others). AI assistance by itself neither guarantees nor rules out software quality. To make an informed
> installation decision, review the project's stated maturity, known limitations, automated test coverage, real-device
> testing, and the extent of human review. The maintainer should replace the fields below with accurate project-specific
> details rather than implying checks that were not performed. See the blueprint's [`AI_POLICY.md`](AI_POLICY.md) for
> guidance.
>
> - **AI assistance:** predominant — written by Claude; the protocol decoder by a separate clean-room session
> - **Human review:** pending
> - **Automated tests:** unit and integration tests with full line coverage, against live packet captures with the
>   serial numbers anonymized
> - **Real-device or service testing:** the decoder's scales were calibrated on a live BDM-800 and BDM-1200-LV in the
>   Rust gateway; this integration has so far only received replayed captures in a development instance
> - **Work behind it:** the reverse engineering of nep-local-gw, 2026
> - **Maturity and known limitations:** early; the BDM-1200-LV energy scale is provisional and the BDM-400 scales were
>   never checked against a meter
>
> If you encounter unexpected behavior, please [open an issue](../../issues) on GitHub.
>
> _This section can be removed or modified if AI assistance was not used in your integration's development._

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

The protocol was reverse-engineered by the contributors of
[nep-local-gw](https://github.com/valdisrigdon/nep-local-gw) (GPL-3.0): Nic0w, who wrote the original gateway,
Michael Cronnelly, kaibae19 and Valdis Rigdon. This integration's decoder does not contain their code: it was written
in a clean room from a facts-only description of the protocol, as recorded in
[docs/development/clean-room](docs/development/clean-room/README.md).

The project scaffolding comes from
[jpawlowski/hacs.integration_blueprint](https://github.com/jpawlowski/hacs.integration_blueprint), © 2025 Julian
Pawlowski, under the MIT License; its notice is kept in
[LICENSES/MIT-hacs-integration-blueprint.txt](LICENSES/MIT-hacs-integration-blueprint.txt).

---

**Made with ❤️ by [@valdisrigdon][user_profile]**

---

[checks]: https://github.com/valdisrigdon/ha-nep-local/actions/workflows/lint.yml
[checks-shield]: https://img.shields.io/github/actions/workflow/status/valdisrigdon/ha-nep-local/lint.yml?branch=main&label=checks&style=for-the-badge
[commits-shield]: https://img.shields.io/github/commit-activity/y/valdisrigdon/ha-nep-local.svg?style=for-the-badge
[commits]: https://github.com/valdisrigdon/ha-nep-local/commits/main
[license-shield]: https://img.shields.io/github/license/valdisrigdon/ha-nep-local.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-%40valdisrigdon-blue.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/valdisrigdon/ha-nep-local.svg?style=for-the-badge
[releases]: https://github.com/valdisrigdon/ha-nep-local/releases
[user_profile]: https://github.com/valdisrigdon

<!-- Optional badge definitions - uncomment if needed:
[buymecoffee]: https://www.buymeacoffee.com/valdisrigdon
[buymecoffeebadge]: https://img.shields.io/badge/buy%20me%20a%20coffee-donate-yellow.svg?style=for-the-badge
[discord]: https://discord.gg/Qa5fW2R
[discord-shield]: https://img.shields.io/discord/330944238910963714.svg?style=for-the-badge
-->
