# ESP-Weaver Integration

English | [简体中文](README_zh.md)

ESP-Weaver is a Home Assistant integration for controlling and managing IoT devices based on Espressif ESP32, ESP32-S3 and ESP32-C series chips from within Home Assistant. Devices are reached over the local network, through the ESP local control protocol.

> [!NOTE]
> The name "Weaver" is inspired by the weaver bird, a master nest-builder that transforms scattered blades of grass into elaborate, tightly woven structures. ESP-Weaver follows the same principle: it brings isolated ESP devices on a network together into a cohesive smart home within Home Assistant.

## Table of Contents

- [Features](#features)
- [Installation](#installation)
- [Device Firmware](#device-firmware)
- [Device Configuration](#device-configuration)
- [Device Profiles](#device-profiles)
- [Known Limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [Architecture](#architecture)
- [References](#references)

## Features

### Local Control

- **Local Communication**: All data exchange occurs within the local network
- **Auto Discovery**: Automatic device detection via mDNS/Zeroconf protocol
- **State Polling**: Device state is read over HTTP every 60 seconds, and immediately when a write fails; the firmware does not push updates to Home Assistant, so a change made in the ESP RainMaker Apps or on the device appears within about a minute
- **Security Modes**: Supports ESP Local Control Sec0 (unencrypted), Sec1 (PoP + AES-CTR), and Sec2 (SRP6a + AES-GCM)
- **Auto Reconnection**: A lost connection is reopened automatically, at once when the device announces itself on the network again; entities stay available through a short interruption, and an action taken meanwhile is still delivered
- **RainMaker Neo**: Devices running ESP RainMaker Neo firmware with local control are discovered and set up in the same way; the integration distinguishes the two by the mDNS service the device advertises

### Common

- **Entity Support**: 25 Home Assistant platforms, from lights and sensors to vacuums and alarm panels

> [!NOTE]
> ESP-Weaver is **local control only**: a device is reached over the local
> network and needs firmware with local control.

### Supported Entity Types

The integration automatically creates corresponding Home Assistant entities based on device-reported configuration:

| Platform | Typical devices and parameters |
|----------|-------------------------------|
| **light** | Power, brightness, hue/saturation, colour temperature, effects |
| **switch** | Switches, outlets, plugs, sockets |
| **sensor** | Temperature, humidity, pressure, battery, IMU gestures, input events |
| **binary_sensor** | Door/window state, motion, vibration, touch |
| **number** | Adjustable thresholds and intervals |
| **select** | A parameter offering a fixed set of values |
| **text** | A free-text parameter, such as a timezone |
| **button** | A parameter that triggers an action, such as reboot |
| **lock** | Locks, and the lock on a garage door |
| **fan** | Speed, direction |
| **cover** | Blinds and garage doors, by position |
| **climate** | Air conditioners and thermostats |
| **media_player** | Speakers and TVs |
| **humidifier** | Setpoint humidity, mode, measured humidity |
| **water_heater** | Setpoint temperature, operation mode |
| **valve** | Open, close, or a position |
| **siren** | Sounding or silent |
| **vacuum** | Activity, suction, battery |
| **lawn_mower** | Mowing, paused, docked |
| **remote** | Power and the activity it is running |
| **alarm_control_panel** | Arming state and the inputs a panel detects |
| **event** | One-time events, such as button presses |
| **date**, **time**, **datetime** | Setpoints, determined by the parameter structure |

The entities a device generates are determined by the product profile it is
bound to when added. Espressif ships profiles for the RainMaker standard device
model and the ESP-Weaver extension types; any other product is covered by a
profile in `<config>/esp_weaver/` or in the profile repository.

## Installation

> **Requirements**:
> - Home Assistant ≥ 2026.11.0 (the core version; any installation method - OS, Supervised, Container or Core)
> - Python ≥ 3.14.2

The Marketplace built into Home Assistant (option 1) is the simplest method.
Home Assistant earlier than 2026.11.0 is supported by ESP-Weaver 0.0.3, not by
later versions.

### Option 1: Marketplace

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=espressif&repository=esp_weaver&category=integration)

Or add it manually:

1. Navigate to **Settings** → **Marketplace**. On first use, select **I understand the risks and agree** and click **Continue**
2. Click **Add from link**, enter `https://github.com/espressif/esp_weaver` under **GitHub link** and click **Add**
3. The first time a repository is added from a link, Home Assistant asks to connect a GitHub account: follow **Connect GitHub**, open the address shown, sign in to GitHub and enter the code
4. Open **ESP-Weaver** in the list and click **Install**, then **Install** again to confirm
5. Click **Set up** to add the first device. A first installation needs no restart; after an update, Marketplace asks for one

### Option 2: HACS Installation

1. Ensure [HACS](https://hacs.xyz/) is installed
2. Click **HACS** in the sidebar to open Home Assistant Community Store
3. Click menu (⋮) → **Custom repositories**
4. In the dialog:
   - **Repository**: Enter `https://github.com/espressif/esp_weaver`
   - **Type**: Select **Integration**
5. Click **ADD**
6. Return to HACS main page, search for **ESP-Weaver** and click **DOWNLOAD**
7. Restart Home Assistant

### Option 3: Samba Share (Home Assistant OS/Supervised)

This option is for a Raspberry Pi or any other Home Assistant OS or Supervised installation.
These installations provide no standard terminal, so Samba is the most direct way to access the
files.

#### Step 1: Install the Samba Share App

1. Navigate to **Settings** → **Apps** → **App store**
2. Search for `Samba share` and install
3. Configure username and password in the app settings; neither may be left empty
4. Start the app

#### Step 2: Connect to Samba Share

Enter the following address in the file manager:

| OS | Connection Address |
|:---|:-------------------|
| Windows | `\\homeassistant.local` or `\\<IP_ADDRESS>` |
| macOS | `smb://homeassistant.local/config` or `smb://<IP_ADDRESS>/config` |
| Linux | `smb://homeassistant.local/config` or `smb://<IP_ADDRESS>/config` |

Enter the **username** and **password** configured in the Samba Share app when prompted.

> [!TIP]
> - If `homeassistant.local` does not resolve, use the Home Assistant IP address instead
> - The IP address is shown under **Settings** → **System** → **Network**, or on the router's admin page
> - **macOS**: Press `⌘+K` in Finder to open "Connect to Server"
> - **Linux**: Press `Ctrl+L` in the file manager to show the address bar, or click "Other Locations" in the sidebar

#### Step 3: Copy Integration Files

Both steps are done on **your own computer**, and the files are then copied into
Home Assistant over the Samba share:

1. Clone the repository: `git clone https://github.com/espressif/esp_weaver.git`
2. Copy the repository's `custom_components/esp_weaver` directory into
   `custom_components/` under `config` in the Samba share, creating that directory
   if it does not exist

Final directory structure:

```
config/
└── custom_components/
    └── esp_weaver/
        ├── __init__.py
        ├── manifest.json
        └── ...
```

#### Step 4: Restart Home Assistant

### Option 4: Script Installation (Core/Container, or with the SSH app)

This option is for environments with SSH or terminal access to the configuration directory.
Home Assistant OS provides no standard terminal by default; use option 1, 2
or 3 there.

```bash
# Clone the repository
git clone https://github.com/espressif/esp_weaver.git
cd esp_weaver

# Run the installer, replacing /config with the actual Home Assistant config path
./install.sh /config
```

Common config paths:
| Installation Type | Config Path |
|-------------------|-------------|
| Home Assistant Core | `~/.homeassistant` |
| Home Assistant Container | The host directory mapped to `/config` in the container |
| Home Assistant Supervised | `/usr/share/hassio/homeassistant` |
| Home Assistant OS (needs the SSH app) | `/config` |

After installation, restart Home Assistant.

### Removing the Integration

1. Navigate to **Settings** → **Devices & services** → **ESP-Weaver**
2. For each device, open its menu (⋮) and choose **Delete**
3. Delete the `custom_components/esp_weaver` directory from your config directory (or uninstall it in Marketplace or HACS)
4. Restart Home Assistant

Profiles you placed in `<config>/esp_weaver/` are not removed; delete that directory as well if you no longer need them.

## Device Firmware

### Local Control Firmware

Local control mode requires devices to run ESP RainMaker firmware with local control enabled (`CONFIG_ESP_RMAKER_LOCAL_CTRL_AUTO_ENABLE`, which is disabled in RainMaker by default; firmware without it does not advertise local control). The [esp-rainmaker](https://github.com/espressif/esp-rainmaker) examples, including `led_light`, already enable it in their `sdkconfig.defaults`, and are written with the standard RainMaker APIs (the `esp_rmaker_*` calls used in [Developing a product profile](docs/developing_a_product_profile.md)).

A device running [ESP RainMaker Neo](https://github.com/espressif/esp-rainmaker-neo-firmware) firmware is supported as well, once its firmware has started Neo's local control service; it then advertises `_esp_rmaker_ctrl._tcp` and is added through the same steps. The sections below describe the classic ESP RainMaker examples.

#### Supported Targets (Local Control)

| ESP32 | ESP32-C2 | ESP32-C3 | ESP32-C5 | ESP32-C6 | ESP32-C61 | ESP32-S3 |
| ----- | -------- | -------- | -------- | -------- | --------- | -------- |
|   ✓   |    ✓     |    ✓     |    ✓     |    ✓     |     ✓     |    ✓     |

#### Getting the Firmware

```bash
# Clone the repository
git clone https://github.com/espressif/esp-rainmaker.git
cd esp-rainmaker/examples/led_light
```

#### Available Examples

The repository provides the following ready-to-use example projects:

| Example | Description |
|---------|-------------|
| `led_light` | Smart light with power switch, brightness, hue and saturation |
| `switch` | Switch device |
| `fan` | Fan with speed control |
| `temperature_sensor` | Temperature sensor |
| `multi_device` | Several devices on one node |

Other RainMaker examples and firmware work the same way, as long as local control is enabled; the standard device types are covered by the built-in profiles.

#### Setting the Model

The built-in profiles are for devices whose model is `*`. The examples set no model, and the result depends on the firmware:

- **Firmware with the `model` mDNS TXT record** advertises its project name (`led_light`) as the model, and is not listed under a built-in product. Add one line to the example's `app_main()`, after `esp_rmaker_node_init()` and before `esp_rmaker_start()`:

  ```c
  esp_rmaker_node_add_model(node, "*");
  ```

- **Firmware without the `model` TXT record** advertises no model and needs no change; it is listed as `Other device-<n>`.

Your own product sets its own model and has its own profile; see [Developing a product profile](docs/developing_a_product_profile.md).

#### Building and Flashing

These are standard ESP RainMaker examples: build and flash them with ESP-IDF as described in the [esp-rainmaker](https://github.com/espressif/esp-rainmaker) repository. Their `sdkconfig.defaults` already enable local control.

## Device Configuration

### Adding a Device

1. Navigate to **Settings** → **Devices & services** → **Add integration**
2. Search for and select **ESP-Weaver**
3. Upload a profile of your own, or skip that step, then choose the device's manufacturer and product; for the example firmware that is **Espressif** and the product named after the device type (`Lightbulb-*` for `led_light`). See [docs/device_profiles_in_detail.md](docs/device_profiles_in_detail.md#publishing-to-the-repository) for publishing a profile to the repository

### Local Control Setup

1. The integration automatically discovers ESP devices on the local network via mDNS
2. Select the target device from the list. Devices that advertise the model
   of the product chosen in the previous step are listed as
   `<product>-<model>-<n>`; firmware that advertises no model (ESP RainMaker
   or ESP RainMaker Neo firmware without the `model` TXT record) is listed
   after them as `Other device-<n>`. The list does not show which SDK a device is built
   on; the integration determines it from the mDNS service the device advertises, and
   checks the device against the product's profile for that SDK.
   The device types the device consists of are checked entity by entity once it is connected
3. If the device asks for a Proof of Possession (PoP) - Sec1 with a PoP, or Sec2 - enter it. The ESP RainMaker Apps show it on the node details page. The step is skipped for a device that needs none

### Choosing the product

Before the device is reached, the flow requires the device's **product**
to be selected, in two steps: manufacturer, then that manufacturer's products. Every file found is listed and
nothing is preselected; identical copies of a product are shown as one line, while
differing versions are shown as one line each, labelled with their source
(`built-in`, `custom file`, `saved`). How the list is
assembled and labelled is covered in the guide under
[Choosing when adding a device](docs/device_profiles_in_detail.md#choosing-when-adding-a-device).

Once the device is connected, it is bound to the chosen product. What the
product resolves against the device - how many entities are created, which are
not, and which device types the product does not declare - is written to
the log once debug logging is enabled (see "Verbose logging" under
[Troubleshooting](#troubleshooting)). A device that stops responding between
the handshake and this step is not added: the flow ends with the reason, and
the device can be added again once it responds.

## Device Profiles

A device reports which parameters it has; a profile defines what those parameters
correspond to in Home Assistant. This mapping layer is implemented as data rather
than code, so supporting a new device requires only YAML and no changes to the
integration.

### One product per device

A profile is a **product**: one YAML file declaring every device type that
product reports, under a `vendor` and a `product` name. Each device is bound to
exactly one product - vendor, then product, chosen before the device is
connected and checked against the device once it is - and resolves against
that file plus a built-in layer of the ten shared RainMaker services. Files are
never merged, no file overrides another, and there is no fallback to another
file: the product the user selected is the one applied.

The list is assembled from three sources - your folder
(`<config>/esp_weaver/`), the built-in files (installed from the
`esp-weaver-profiles` PyPI package), and cached copies kept from earlier
bindings.
Which product a device
belongs to is determined by its `model`; the device types it reports are then
resolved entity by entity, so a type the product declares but the device does
not report creates no entity. How the list is assembled, labelled and
matched is covered in the guide under
[Choosing when adding a device](docs/device_profiles_in_detail.md#choosing-when-adding-a-device).

### The built-in products

Espressif ships 35 files for ESP RainMaker devices, one per useful known
device type and named after it (19 RainMaker standard types and 16 extension
types). The same 35 types are shipped again for ESP RainMaker Neo devices,
which report some parameters differently; the files have the same names and
the same product IDs, and differ only in their directory. Each type is one
line of the product list: the integration determines which SDK a device is
built on from the mDNS service it advertises, and the selected device is
bound to the file for its SDK. The files are installed with the integration
as the `esp-weaver-profiles` package, and can be read under
[`vendors/espressif/`](https://github.com/espressif/esp-weaver-profiles/tree/main/vendors/espressif)
in the profile repository, in `classic/` and `neo/`.
`esp.device.other` and `esp.device.thread-br` are omitted
because neither has an entity mapping; a real product using the former needs
its own profile. Each built-in file declares exactly one type, so a node of
several types - for example the esp-rainmaker `multi_device` example - needs a
profile that declares those types together; no such profile is built in, and one is
written by copying the blocks (see below). How to copy them, by device type, is described in the
[development guide](docs/developing_a_product_profile.md#writing-a-profile).

One more file is built in, `service_layer.yaml`. It is not among the product
files: it comes with the `aioespweaver` library the integration is built on.
It is the service layer: the mapping of the standard
RainMaker services (time zone, reboot, factory reset and so on), shared by
every product of either SDK. It is not a product and is not in the product list;
a product profile need not declare these services.

The exceptions are `date`, `time` and `datetime`: these are not device types but
entities determined by the parameter structure - a string parameter that
carries a date is the `date` entity, for instance - so the firmware
developer's profile has to name the parameter.

### Writing a product profile

Writing a profile takes three steps: copy the `- type:` block of every device type the node
reports from the built-in file of that type into one file; adjust the blocks to
match the firmware; and place the file in `<config>/esp_weaver/`, where it can be
selected the next time a device is added or a **Configure** dialog is opened.
The detailed procedure is in
[Developing a product profile](docs/developing_a_product_profile.md#writing-a-profile).

Observe the following three rules:

- `type`, `name` and `param` are matched exactly, case included; a mismatch
  raises no error; the entity is silently omitted.
- A product profile has to declare **every** device type of the node;
  nothing is filled in from another file.
- `key` must not change once in use, or the entity is replaced and its
  history lost.

Add `vendor`, `product` and `model` at the top of the file, with
`vendor_label` and `product_label` as the display names and
`vendor_labels` / `product_labels` for their translations.
The folder is located outside the integration, so upgrading ESP-Weaver does not
overwrite files placed there. A file can be placed there in three ways: copy it
over Samba, SSH or a file editor app; upload it on the first step of
**Add integration** → **ESP-Weaver**; or pass `esp_weaver.reload` a `url` to
download it from.

### Updates

When a device is added, the integration stores a copy of the selected product's content, and
the device keeps using that copy. Editing a file, or upgrading the `esp-weaver-profiles`
package, therefore changes no device that has already been added. Where
a product's current content differs from what its devices are bound to, a
repair offers the update for every device on that product together;
confirming applies it, and a single device is moved to another product from
its **Configure** dialog. `esp_weaver.reload` re-reads the folders, refreshes
those repairs, and reloads every device; it is
available to administrators only. How an edit takes effect, and the common mistakes, are described in the
guide under [How an edit takes effect](docs/device_profiles_in_detail.md#how-an-edit-takes-effect).

Profiles that fail to load are reported as repairs rather than failing setup,
and devices bound to them keep the content they were bound to.

### Further documentation

Two guides are provided, one for writing a profile and one for reference.
[Developing a product profile](docs/developing_a_product_profile.md) covers the
complete process for a firmware developer, from the firmware declarations
to a first working profile and its first verification. [Device profiles in detail](docs/device_profiles_in_detail.md)
specifies how the list is assembled and chosen, how an edit takes effect, the
effect of editing each field on existing entities, several devices and
several files, publishing to the repository, troubleshooting by symptom,
and a complete field reference.

Two further documents follow a single example from start to finish.
[ESP-Weaver User Guide: Integrating RainMaker Devices with Home Assistant](docs/esp_weaver_user_guide.md)
adds a board running the `led_light` example to Home Assistant step by step, and
[ESP-Weaver: Product Profile and Firmware Mapping](docs/esp_weaver_product_profile_and_firmware_mapping.md)
shows which lines of that firmware each part of its profile corresponds to.

## Known Limitations

- **Discovery is mDNS only.** A device is added from the list the integration
  discovers on the local network (`_esp_local_ctrl._tcp.local.`, or
  `_esp_rmaker_ctrl._tcp.local.` for ESP RainMaker Neo); there is no
  field for an IP address or host name. Home Assistant and the device have to
  be on the same network segment, or mDNS has to be relayed across them.
- **One product per device.** A device is bound to exactly one profile. A node
  that reports several device types needs a profile declaring all of them
  together; the built-in products each declare one type.
- **Matching is exact.** Device type names and parameter names in the profile
  have to be spelled as the firmware reports them. Nothing is guessed and
  nothing falls back to another file.
- **Only the parameters the firmware reports exist.** An entity whose
  parameter the device did not report is not created; with debug logging enabled,
  the log names them when the device is added.
- **State is polled, not pushed.** Neither local control protocol notifies
  Home Assistant of a change. An action from Home Assistant is sent at once;
  a change made in the ESP RainMaker Apps or on the device itself is seen at the
  next poll, up to about a minute later. Allow for that delay in automations
  that react to the device's state.
- **One local control session per device.** The device keeps a single
  session. When one of the ESP RainMaker Apps controls the device over the
  local network, it takes the session from Home Assistant, which opens it again on
  its next action or poll. Entities stay available meanwhile and the action
  is still delivered, one to two seconds later than usual.
- **Local control only.** A device is controlled over the local network and
  needs firmware with local control; there is no cloud control.
- **Firmware updates and RainMaker scenes are not offered.** The device page
  shows the running firmware version, but installing firmware and the scenes
  stored on the device are handled by the ESP RainMaker Apps; use Home Assistant's own
  scenes instead.

## Troubleshooting

**No devices were found.** The device is not advertising
`_esp_local_ctrl._tcp` (`_esp_rmaker_ctrl._tcp` for ESP RainMaker Neo) where
Home Assistant can receive it. Check that the
firmware has local control enabled, that the device has joined the Wi-Fi
network, and that it is on the same network segment as Home Assistant (or
that mDNS is relayed between them). Wait a few seconds after the device
boots and open **Add integration** again.

**All discovered devices have already been added.** Every device on the
network already has an entry. To move a device to another product, open its
**Configure** dialog instead of adding it again.

**Devices found but not yet added: N. None match the selected product.** The device advertises a
model other than the one the selected product declares. Firmware with the `model` TXT record
that sets no model advertises its project name; see
[Setting the Model](#setting-the-model).

**The PoP is invalid / Enter the device PoP.** The device runs Sec1 or Sec2
and the PoP entered does not match the device's PoP. The PoP is shown
on the node details page of the ESP RainMaker Apps; it is not a Wi-Fi password.

**The device did not respond during connection setup** or **did not provide
the information needed to add it.** The device was found but did not respond in time. No device was
added; wait a few seconds and add it again.

**The device shows "Retrying setup".** It did not answer when Home Assistant
started or when it was reloaded. Home Assistant tries again on its own at
growing intervals, up to ten minutes apart, and the entities are back once
the device answers. A device that is switched back on is not left waiting
for the next attempt: it is set up as soon as it announces itself on mDNS.
If its IP address changed in the meantime, the new address is taken from
mDNS.

**The device is unavailable after it was working.** The integration polls
every 60 seconds, so a device that lost power or Wi-Fi is noticed at the next
poll or action, within about a minute. Its entities stay available for 5
more seconds, which is enough for a session that only has to be reopened,
and become unavailable if the device is still not reached. The integration
then keeps reconnecting: at once, then at intervals of 1, 2, 4, 8, 16 and 30
seconds, and repeats the whole sequence with every poll. A device that joins the network again announces
itself over mDNS and is reconnected at once, usually within a few seconds;
if its IP address changed, the new address is taken from mDNS. A device that
stays unavailable is usually offline or has rebooted into a state where local
control is not running.

**An action takes one to two seconds, or the state flickers once.** The
session had been taken over, usually by one of the ESP RainMaker Apps on the same
network, and was reopened before the action was sent. See
[Known Limitations](#known-limitations).

**Failed to set up, or the device has no entities.** "Failed to set up"
means the product content the device was bound to is no longer stored, or the
device has no binding; the integration page shows the reason, and the remedy
is to remove the device and add it again. A device with no entities reports a
device type the bound product does not declare; the log names the type in a
line containing `no profile declares`. The profile guide covers both in
[Troubleshooting](docs/device_profiles_in_detail.md#troubleshooting).

**A write is refused or fails.** The error message states whether the device
refused the value (the parameter is read-only in the firmware, or the value
is out of range) or could not be reached. In both cases the device's actual
state is read back at once. A device that could not be reached is
reconnected as described above, and becomes unavailable if it is still not
reached 5 seconds after the connection was lost.

**Verbose logging.** To enable debug logging, click **Enable debug logging** on
the ESP-Weaver integration page (**Settings** → **Devices & services** →
**ESP-Weaver**), or go to **Settings** → **Tools** → **Actions** and call
`logger.set_level` with both `custom_components.esp_weaver: debug` and
`aioespweaver: debug`; it takes effect at once; the `logger:` section of
`configuration.yaml` makes it permanent.
The diagnostics download on the device page (**⋮** → **Download
diagnostics**) carries the node's reported structure and the bound profile,
and should be attached to a bug report.

## Architecture

This integration follows a layered architecture adhering to the single responsibility principle.
The layers below the coordinator are the [`aioespweaver`](https://pypi.org/project/aioespweaver/)
library, which knows nothing of Home Assistant; the integration requires it, and Home Assistant
installs it:

```
┌─────────────────────────────────────────────────────────────┐
│                    Home Assistant Core                       │
├─────────────────────────────────────────────────────────────┤
│  Platforms: light.py, sensor.py, binary_sensor.py, ...      │
├─────────────────────────────────────────────────────────────┤
│  coordinator.py (ESPDataUpdateCoordinator)                  │
│  └── Data updates, availability checks, reconnection        │
├─────────────────────────────────────────────────────────────┤
│  aioespweaver.client.device_api (ESPWeaverApi)              │
│  └── Main API coordinator, delegates to managers            │
├─────────────────────────────────────────────────────────────┤
│  aioespweaver.client.client (ESPLocalCtrlClient)            │
│  └── ESP Local Control protocol                             │
│  aioespweaver.client.neo_client (RMakerNeoClient)           │
│  └── ESP RainMaker Neo local control protocol               │
├─────────────────────────────────────────────────────────────┤
│  aioespweaver.managers (Manager Classes)                    │
│  ├── DeviceRegistry      - Device state registry            │
│  ├── AvailabilityManager - Availability detection           │
│  ├── ConnectionManager   - Connection lifecycle             │
│  ├── PropertyManager     - Property read/write & messaging  │
│  └── DeviceDiscoveryManager - Entity discovery              │
└─────────────────────────────────────────────────────────────┘
```

### Core Components

| Component | File | Responsibility |
|-----------|------|----------------|
| **Coordinator** | `coordinator.py` | Data polling, availability checks, connection monitoring |
| **Entity Base** | `entity.py` | Base entity classes; availability follows the coordinator |
| **ESPWeaverApi** | `aioespweaver.client.device_api` | Top-level API coordinator |
| **DeviceRegistry** | `aioespweaver.managers.device_registry` | Centralized device state management |
| **ConnectionManager** | `aioespweaver.managers.connection_manager` | Connection establishment, reconnection |
| **PropertyManager** | `aioespweaver.managers.property_manager` | Property operations, event dispatching |
| **DeviceDiscoveryManager** | `aioespweaver.managers.entity_discovery` | Configuration parsing, entity discovery |
| **ESPLocalCtrlClient** | `aioespweaver.client.client` | Protocol-level local device communication |
| **RMakerNeoClient** | `aioespweaver.client.neo_client` | The same for an ESP RainMaker Neo device: its own endpoints, read and written request by request |

## References

| Resource | Link |
|----------|------|
| ESP-Weaver firmware example | [esp-rainmaker `led_light`](https://github.com/espressif/esp-rainmaker/tree/master/examples/led_light) |
| ESP RainMaker | [github.com/espressif/esp-rainmaker](https://github.com/espressif/esp-rainmaker) |
| ESP RainMaker Neo | [github.com/espressif/esp-rainmaker-neo-firmware](https://github.com/espressif/esp-rainmaker-neo-firmware) |
| ESP-Weaver Profiles | [github.com/espressif/esp-weaver-profiles](https://github.com/espressif/esp-weaver-profiles) |
| ESP Local Control | [ESP-IDF Programming Guide](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/api-reference/protocols/esp_local_ctrl.html) |
| Home Assistant Dev | [developers.home-assistant.io](https://developers.home-assistant.io/) |
