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

- **Easy Setup**: Simple configuration through the UI - no YAML required
- **Air Quality Monitoring**: Track AQI and PM2.5 levels in real-time
- **Filter Management**: Monitor filter life and get replacement alerts
- **Smart Control**: Adjust fan speed, target humidity, and operating modes
- **Child Lock**: Safety feature to prevent accidental changes

<details>
<summary><strong>Setup and maintenance features</strong></summary>

- **Diagnostic Info**: View filter life, runtime hours, and device statistics
- **Reconfigurable**: Change credentials anytime without removing the integration
- **Options Flow**: Choose when the filter replacement warning turns on
- **Custom Actions**: Advanced control with built-in actions

</details>

**This integration will set up the following platforms.**

| Platform        | Description                                              |
| --------------- | -------------------------------------------------------- |
| `sensor`        | Air quality index (AQI), PM2.5, filter life, and runtime |
| `binary_sensor` | API connection status and filter replacement alert       |
| `switch`        | Child lock and LED display controls                      |
| `select`        | Fan speed selection (Low/Medium/High/Auto)               |
| `number`        | Target humidity setting (30-80%)                         |
| `button`        | Reset filter timer after replacement                     |
| `fan`           | Air purifier fan control with speed settings             |

> [!TIP]
> **Interactive Demo:** The entities are interconnected for demonstration.
> Press the **Reset Filter Timer** button to see **Filter Life Remaining** update to 100%.
> Changing the **Air Purifier** fan speed syncs the **Fan Speed** select, and vice versa.

## 🚀 Quick Start

### Step 1: Install the Integration

**Prerequisites:** Home Assistant 2026.12 or newer, which has the Marketplace built in (**Settings** → **Marketplace**).

In the Marketplace, open this repository and select **Download**. It loads right away, without a restart.

<!-- ha-marketplace:exclude-start -->

Click the button below to open this repository in the Marketplace:

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jpawlowski&repository=ha-nep-local&category=integration)

An installation made through HACS earlier carries over to the Marketplace on its own.

> [!NOTE]
> The My Home Assistant redirect will first take you to a landing page. Click the button there to open your Home Assistant instance.

<details>
<summary><strong>Manual Installation (Advanced)</strong></summary>

If you prefer not to use the Marketplace:

1. Download `nep_local.zip` from the [latest release][releases]
2. Unpack it into a new folder `custom_components/nep_local/` in your Home Assistant configuration directory; its files are at the root of the archive
3. Restart Home Assistant

</details>
<!-- ha-marketplace:exclude-end -->

### Step 2: Add and Configure the Integration

**Important:** Install the integration first (see Step 1).

#### Option 1: One-Click Setup (Quick)

Click the button below to open the configuration dialog:

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=nep_local)

Follow the setup wizard:

1. Enter your username
2. Enter your password
3. Click Submit

That's it! The integration will start loading your data.

#### Option 2: Manual Configuration

1. Go to **Settings** → **Devices & Services**
2. Click **"+ Add Integration"**
3. Search for "NEP Local"
4. Follow the same setup steps as Option 1

### Step 3: Adjust Settings (Optional)

After setup, you can adjust options:

1. Go to **Settings** → **Devices & Services**
2. Find **NEP Local**
3. Click **Configure** to adjust:
   - Update interval (how often to refresh data)
   - Enable debug logging

You can also **Reconfigure** your credentials anytime without removing the integration.

### Step 4: Start Using!

The integration creates several entities for your air purifier:

- **Sensors**: Air quality index, PM2.5 levels, filter life remaining, total runtime
- **Binary Sensors**: API connection status, filter replacement alert
- **Switches**: Child lock, LED display control
- **Select**: Fan speed (Low/Medium/High/Auto)
- **Number**: Target humidity (30-80%)
- **Button**: Reset filter timer
- **Fan**: Air purifier fan control

Find all entities in **Settings** → **Devices & Services** → **NEP Local** → click on the device.

## Available Entities

### Sensors

- **Air Quality Index (AQI)**: Real-time air quality measurement (0-500 scale)
  - Includes air quality category (Good/Moderate/Unhealthy/etc.)
  - Health recommendations based on current AQI
- **PM2.5**: Fine particulate matter concentration in µg/m³
- **Filter Life Remaining** (Diagnostic): Shows remaining filter life as percentage
- **Total Runtime** (Diagnostic): Total operating hours of the device

### Binary Sensors

- **API Connection**: Shows whether the connection to the API is active
  - On: Connected and receiving data
  - Off: Connection lost or authentication failed
  - Shows update interval and API endpoint information
- **Filter Replacement Needed**: Alerts when filter needs replacement
  - Shows estimated days remaining
  - Turns on when filter life is low

### Switches

- **Child Lock**: Prevents accidental button presses on the device
  - Icon changes based on state (locked/unlocked)
- **LED Display**: Enable/disable the LED display
  - Disabled by default - enable in entity settings if needed

### Select

- **Fan Speed**: Choose from Low, Medium, High, or Auto
  - Icon changes dynamically based on selected speed
  - Auto mode adjusts speed based on air quality
  - Syncs bidirectionally with the Air Purifier fan entity

### Number

- **Target Humidity**: Set desired humidity level (30-80%)
  - Adjustable in 5% increments
  - Displayed as a slider in the UI

### Button

- **Reset Filter Timer**: Reset the filter life to 100%
  - Press to reset after replacing the filter
  - Instantly updates the Filter Life Remaining sensor

### Fan

- **Air Purifier**: Control the air purifier fan speed and power
  - Three speed levels: Low, Medium, High
  - Syncs bidirectionally with the Fan Speed select entity
  - Turn on/off functionality

## Custom Actions

The integration provides actions for advanced automation:

### `nep_local.your_action_name`

Perform a custom action (customize this for your needs).

<details>
<summary><strong>Example</strong></summary>

```yaml
action: nep_local.your_action_name
data:
  # Add your parameters here
```

</details>

### `nep_local.refresh_data`

Manually refresh data from the API without waiting for the update interval.

<details>
<summary><strong>Example</strong></summary>

```yaml
action: nep_local.refresh_data
data:
  config_entry_id: 01JG3T2Q6Z9K4V8P0N5R7X2M1A # your config entry; the action editor lets you pick it
```

</details>

Use these actions in automations or scripts for more control.

## Configuration Options

### During Setup

| Name     | Required | Description           |
| -------- | -------- | --------------------- |
| Username | Yes      | Your account username |
| Password | Yes      | Your account password |

### After Setup (Options)

You can change these anytime by clicking **Configure**:

| Name             | Default | Description                |
| ---------------- | ------- | -------------------------- |
| Update Interval  | 1 hour  | How often to refresh data  |
| Enable Debugging | Off     | Enable extra debug logging |

## Troubleshooting

### Authentication Issues

#### Reauthentication

If your credentials expire or change, Home Assistant will automatically prompt you to reauthenticate:

1. Go to **Settings** → **Devices & Services**
2. Look for **"Action Required"** or **"Configuration Required"** message on the integration
3. Click **"Reconfigure"** or follow the prompt
4. Enter your updated credentials
5. Click Submit

The integration will automatically resume normal operation with the new credentials.

#### Manual Credential Update

You can also update credentials at any time without waiting for an error:

1. Go to **Settings** → **Devices & Services**
2. Find **NEP Local**
3. Click the **3 dots menu** → **Reconfigure**
4. Enter new username/password
5. Click Submit

#### Connection Status

Monitor your connection status with the **API Connection** binary sensor:

- **On** (Connected): Integration is receiving data normally
- **Off** (Disconnected): Connection lost or authentication failed
  - Check the binary sensor attributes for diagnostic information
  - Verify credentials if authentication failed
  - Check network connectivity

### Enable Debug Logging

To enable debug logging for this integration, add a `logger` entry to your `configuration.yaml`:

<details>
<summary><strong>Debug logging configuration</strong></summary>

```yaml
logger:
  default: info
  logs:
    custom_components.nep_local: debug
```

</details>

<details>
<summary><strong>Download diagnostics</strong></summary>

1. Go to **Settings** → **Devices & Services** → **NEP Local**
2. Open the **3 dots menu** and select **Download diagnostics**

</details>

### Common Issues

#### Authentication Errors

If you receive authentication errors:

1. Verify your username and password are correct
2. Check that your account has the necessary permissions
3. Wait for the automatic reauthentication prompt, or manually reconfigure
4. Check the API Connection binary sensor for status

#### Device Not Responding

If your device is not responding:

1. Check the **API Connection** binary sensor - it should be "On"
2. Check your network connection
3. Verify the device is powered on
4. Check the integration diagnostics (see **Download diagnostics** above)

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
> - **AI assistance:** limited / substantial / predominant
> - **Human review:** complete / partial / spot-checked / not performed
> - **Automated tests:** [describe or state "not performed"]
> - **Real-device or service testing:** [describe or state "not performed"]
> - **Work behind it:** [devices or accounts tested, how long it has been maintained, or state "not stated"]
> - **Maturity and known limitations:** [describe]
>
> If you encounter unexpected behavior, please [open an issue](../../issues) on GitHub.
>
> _This section can be removed or modified if AI assistance was not used in your integration's development._

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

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
[user_profile]: https://github.com/jpawlowski

<!-- Optional badge definitions - uncomment if needed:
[buymecoffee]: https://www.buymeacoffee.com/jpawlowski
[buymecoffeebadge]: https://img.shields.io/badge/buy%20me%20a%20coffee-donate-yellow.svg?style=for-the-badge
[discord]: https://discord.gg/Qa5fW2R
[discord-shield]: https://img.shields.io/discord/330944238910963714.svg?style=for-the-badge
-->
