# ESP-Weaver User Guide: Integrating RainMaker Devices with Home Assistant

[中文](esp_weaver_user_guide_zh.md)

[ESP-Weaver](https://github.com/espressif/esp_weaver) is a Home Assistant integration developed by Espressif that brings ESP RainMaker and ESP RainMaker Neo devices into Home Assistant. As long as the device firmware has local control enabled, ESP-Weaver can discover and connect to the device on the local network and map its parameters to standard entities such as `light`, `switch`, and `sensor`. Firmware that already has local control enabled needs no changes, and Home Assistant does not need to sign in to a RainMaker account.

This guide is for readers with some development experience who want to try ESP-Weaver hands-on: you have used a development board, can read a serial log, and have a Home Assistant instance or are willing to set one up. It walks through the whole process with one development board and Espressif's `led_light` example firmware (ESP RainMaker). The firmware is flashed from a web page, so no ESP-IDF setup is needed. At the end, you will have a light in Home Assistant that you can switch, dim, and color, together with supporting entities such as reboot and time zone. An ESP RainMaker Neo device is added in the same steps; the differences are listed under [Next steps](#next-steps).

For everything else, see the matching document:

- All installation methods, the supported entity types and the known limitations: the [README](../README.md);
- Making your own product support ESP-Weaver: [ESP-Weaver: Product Profile and Firmware Mapping](esp_weaver_product_profile_and_firmware_mapping.md) and [Developing a product profile: from firmware to Home Assistant](developing_a_product_profile.md);
- All details of how the integration handles a profile: [Device profiles in detail](device_profiles_in_detail.md).

## Overview

![The overall flow from flashing to entities: flash led_light from the Evaluation Hub website, provision with the ESP RainMaker Apps, install ESP-Weaver and add the device in Home Assistant, get entities](figures/esp-weaver-user-guide-overview-en.png)

The eight numbered actions in the figure are grouped into six steps in this guide. The first three steps are on the device side, the last three in Home Assistant:

| Step | Where | Result |
|---|---|---|
| [Step 1: Flash the led_light firmware](#step-1-flash-the-led_light-firmware) | Browser on your computer (Evaluation Hub website) | The board runs the `led_light` firmware and the console shows a provisioning QR code |
| [Step 2: Provision the board](#step-2-provision-the-board) | ESP RainMaker Apps | The board is connected to Wi-Fi and the device `Light` appears in the app |
| [Step 3: Note down the local control PoP](#step-3-note-down-the-local-control-pop) | Browser on your computer (web console) | You have an 8-character PoP |
| [Step 4: Install ESP-Weaver](#step-4-install-esp-weaver) | Home Assistant | ESP-Weaver can be found in the integration list |
| [Step 5: Add the device](#step-5-add-the-device) | Home Assistant | The device `Light` appears on the ESP-Weaver integration page |
| [Step 6: Verify the entities](#step-6-verify-the-entities) | Home Assistant | You can control the light on the board from Home Assistant |

The process relies on only three mechanisms. Understanding them simplifies troubleshooting:

1. Once the board is connected to Wi-Fi, it starts the local control service: it advertises `_esp_local_ctrl._tcp` over mDNS and serves an HTTP interface on port 8080.
2. ESP-Weaver discovers the device over mDNS, completes a secure handshake with it using the local control PoP, and then reads the node configuration and parameters the device reports.
3. ESP-Weaver creates entities according to the product profile you select in the wizard. A product profile is a YAML file that describes which entities the device parameters map to.

## What you need

| Item | Requirement |
|---|---|
| Development board | One ESP32, ESP32-C3, ESP32-C6, or ESP32-S3 development board and a USB data cable. The Evaluation Hub provides prebuilt firmware for these boards; a board with an on-board RGB LED is recommended so that you can see the light change. For all chips supported by ESP-Weaver, see the [README](../README.md#device-firmware) |
| Computer | Chrome or Edge installed. Web flashing relies on Web Serial and does not work in other browsers |
| App | ESP RainMaker Apps, used to provision the board. The "ESP RainMaker Home App" panel on the right of the Evaluation Hub page offers a web app and a phone app: the web app runs in the page and requires no installation; the phone app is downloaded from the **Phone app** tab (Global and China builds are available). Both need an ESP RainMaker account |
| Home Assistant | 2026.11.0 or later, with any installation method (such as OS or Container) |
| Network | A 2.4 GHz Wi-Fi network (the provisioning instructions on the Evaluation Hub ask for 2.4 GHz). Home Assistant and the board must be on the same local network segment; the reason is explained below |

### If you do not have Home Assistant yet

**A Raspberry Pi is recommended.** Prepare a Raspberry Pi 4 or 5 (2 GB of RAM or more), its power supply, a microSD card of 32 GB or more, and an Ethernet cable. On your computer, use [Raspberry Pi Imager](https://www.raspberrypi.com/software/) to write Home Assistant OS to the microSD card, then connect the Raspberry Pi by cable to the router that provides the Wi-Fi network the board will use. For detailed steps, see the [official Raspberry Pi installation guide](https://www.home-assistant.io/installation/raspberrypi). Home Assistant is then directly on the local network and needs no extra network setup.

If you prefer to set up the host yourself, you can also run Home Assistant on a computer, such as a Linux host. See the [Home Assistant installation guide](https://www.home-assistant.io/installation/). This method is prone to network configuration problems; each of the two common methods has one network setting that must be correct:

- **Home Assistant OS in a virtual machine** (such as VirtualBox or KVM): the virtual machine's network adapter must be in **bridged mode**.
- **Home Assistant Container in Docker** (Linux host): the container must be started with `--network=host`. The official `docker run` command already includes it.

The reason is that ESP-Weaver discovers devices only through mDNS and provides no field for entering an IP address, and mDNS advertisements do not cross a virtual machine's NAT network or Docker's default bridge network. For the same reason, Home Assistant does not receive the device's advertisements if the router has AP isolation enabled, the board is connected to a guest network, or Home Assistant and the board are on different VLANs.

## Step 1: Flash the led_light firmware

1. Open the [Light example page on the ESP RainMaker Evaluation Hub](https://evaluation.rainmaker.espressif.com/en/specs?id=RainMaker_led_light) in Chrome or Edge on your computer and find the "Flash and try it" section. Keep the default public deployment.
2. **Connect**: connect the board to the computer with the USB cable, click **Connect**, and select the board's serial port from the list the browser shows. Once connected, the detected chip (for example `ESP32C6`) is shown above the console.
3. **Flash**: click **Flash Device**, then **Erase and flash**, and wait about a minute. The firmware is provided by the page; you do not build it yourself.
4. **Reset**: click **Reset**, or press the reset button on the board. After the board restarts, the console shows a provisioning QR code and a log line starting with `QRCODE:`. The `pop` value in that line is the provisioning PoP, which you need in the next step.

The console at the bottom of the page is the board's serial monitor. **Keep this page open**: in step 3 you will read the local control PoP from the console log.

## Step 2: Provision the board

This step corresponds to "Pair" on the Evaluation Hub page and is done with the ESP RainMaker Apps. The phone app is used as the example below; if you use the web app on the right of the page, follow the instructions on the page.

1. In the "ESP RainMaker Home App" panel on the right of the Evaluation Hub page, switch to the **Phone app** tab and install the app on your phone as the page describes.
2. Open the app, sign up, and sign in.
3. Turn on Bluetooth on the phone, tap **+** in the app, and connect to the board in either of these ways:
   - Choose **Scan QR Code** and scan the QR code shown in the console;
   - Choose **Bluetooth**, select the device named in the console log, whose name starts with `PROV_`, then enter the provisioning PoP from the `QRCODE:` log line of step 1.
4. Select the 2.4 GHz Wi-Fi network and enter its password as prompted, then wait for provisioning to finish.

After provisioning, a device named `Light` appears in the app's device list. Toggle it in the app, and the LED on the board follows.

## Step 3: Note down the local control PoP

Once the board is connected to Wi-Fi, a log line starting with `esp_rmaker_param: Reporting params (init)` appears in the console:

```text
I (12751) esp_rmaker_param: Reporting params (init): {"Light":{"Name":"Light","Power":true,"Brightness":25,"Hue":180,"Saturation":100},"Time":{"TZ":"Asia/Shanghai","TZ-POSIX":"CST-8"},"Schedule":{"Schedules":[]},"Scenes":{"Scenes":[]},"System":{"Reboot":false,"Factory-Reset":false,"Wi-Fi-Reset":false},"Local Control":{"POP":"a1b2c3d4","Type":2}}
```

This line lists all parameters the device reports. The value of `POP` under `"Local Control"` at the end (`a1b2c3d4` in this example) is the local control PoP. Write it down. `Type` is the security type used by local control and does not need to be recorded.

Three things are worth knowing about the local control PoP:

- The firmware generates it randomly the first time local control is enabled and stores it on the device. It stays the same across restarts and is regenerated after a factory reset.
- The log line is printed again every time the board starts and connects to Wi-Fi. If the log was cleared or has scrolled away, reset the board to see it again.
- The node details page of the ESP RainMaker Apps shows the same value. Use that page when no serial log is available, for example with a finished product.

> [!IMPORTANT]
> A RainMaker device has two PoPs: the provisioning PoP (the `pop` in the provisioning QR code and the `QRCODE:` log line, used only during provisioning) and the local control PoP (the `POP` under `"Local Control"`). ESP-Weaver needs the latter. Entering the provisioning PoP results in an invalid PoP error.

### Optional: check that the device is advertising on the local network

If you want to make sure the device side is ready before moving on to Home Assistant, query the mDNS service from a computer on the same local network as the board:

```bash
# Linux (requires avahi-utils)
avahi-browse -rt _esp_local_ctrl._tcp

# macOS
dns-sd -B _esp_local_ctrl._tcp
```

Normally you see one `_esp_local_ctrl._tcp` service record whose instance name is the device's node ID; `avahi-browse` also shows port `8080` and the `node_id` in the TXT record. Whether the TXT record also has a `model` entry decides how the device is shown in [the device list of step 5](#4-select-device). If nothing is found here, Home Assistant will not find the device either; see [No devices in the device list](#no-devices-in-the-device-list) first.

## Step 4: Install ESP-Weaver

ESP-Weaver is a custom integration. It is currently not in the default catalog of the Marketplace, so you add it by its repository URL:

```text
https://github.com/espressif/esp_weaver
```

Installation through the Marketplace built into Home Assistant is recommended. ESP-Weaver needs Home Assistant 2026.11.0 or later; the version is shown under **Settings** → **About**. During installation, the Home Assistant host must be able to reach GitHub.

### Install through the Marketplace

1. Go to **Settings** → **Marketplace**. The first time you open it, a risk notice appears; select **I understand the risks and agree**, then **Continue**.
2. Select **Add from link** in the upper-right corner.

   ![Marketplace page: the Add from link button in the upper-right corner](figures/ui_png/ui-marketplace-add-from-link-en.png)

3. Enter the repository URL above under "GitHub link" and select **Add**.

   ![Add from a GitHub link dialog: the ESP-Weaver repository URL entered under GitHub link](figures/ui_png/ui-marketplace-add-from-link-dialog-en.png)

4. The first time you add a custom repository, Home Assistant asks you to connect a GitHub account:
   1. A **Connect GitHub** explanation page appears; select **Continue**.
   2. The next page shows the URL `https://github.com/login/device` and a code. Open that URL in a browser, sign in to GitHub, enter the code, and complete the authorization.
   3. After GitHub reports that the authorization succeeded, return to Home Assistant. When the page shows **Reconfiguration was successful**, select **Close**.
5. When **ESP-Weaver** appears in the list, open it. The detail page shows that it is not installed and lists an available version; select **Install**.
6. A confirmation dialog states that you install this at your own risk; select **Install** again.
7. When the installation finishes, select **Set up** to open the add wizard in [step 5](#step-5-add-the-device). You can also open the wizard later from **Settings** → **Devices & services** → **Add integration** by searching for ESP-Weaver.

### Other ways to install

ESP-Weaver can also be installed in one of the following ways:

- **Manual installation**: copy the `custom_components/esp_weaver` directory of the repository into `custom_components/` under the Home Assistant configuration directory, then restart Home Assistant. Detailed instructions and an install script are in the [Installation section of the README](../README.md#installation).
- **HACS**: if you already use [HACS](https://hacs.xyz/docs/use/), you can also add the repository URL above as a custom repository in HACS, download ESP-Weaver, and restart Home Assistant.

To confirm the installation, go to **Settings** → **Devices & services** → **Add integration** and search for `ESP-Weaver`. If it is found, the integration has been loaded.

## Step 5: Add the device

Go to **Settings** → **Devices & services** → **Add integration**, then search for and select **ESP-Weaver** to open the add wizard. The wizard has 5 pages. For the `led_light` example, do the following on each page:

| Page | Title on the page | What to do for the `led_light` example |
|---|---|---|
| 1. Upload a product profile | Add an ESP-Weaver device | Do not upload anything; select **Next** |
| 2. Select manufacturer | Select manufacturer | Select **Espressif** |
| 3. Select product | Select Espressif product | Select **Lightbulb-\*** |
| 4. Select device | Select device | Select **Other device-1** |
| 5. Enter PoP | Enter Proof of Possession (PoP) | Enter the local control PoP noted in step 3 |

From page 2 on, each page has an **Action** drop-down at the bottom. It defaults to **Next**; keep the default and select **Submit** to go to the next page. To go back and change something, set it to **Previous** and select **Submit**.

### 1. Upload a product profile

This page is for uploading a product profile you wrote yourself (`.yaml` or `.yml`). The `led_light` example uses a product profile built into ESP-Weaver, so nothing needs to be uploaded; select **Next**.

![Add wizard page 1: upload a product profile](figures/ui_png/ui-wizard-upload-profile-en.png)

### 2. Select manufacturer

Product profiles are grouped by manufacturer. This page only narrows down the product list on the next page; no sign-in or account linking is involved. Select **Espressif**.

![Add wizard page 2: select the manufacturer](figures/ui_png/ui-wizard-select-vendor-en.png)

### 3. Select product

Select **Lightbulb-\***.

![Add wizard page 3: select the product](figures/ui_png/ui-wizard-select-product-en.png)

Two points on this page are prone to error or misreading:

- **Select "Lightbulb", not "Light".** They are different RainMaker device types. The `led_light` firmware declares the device type `esp.device.lightbulb`, which corresponds to "Lightbulb". Product profiles match device types exactly: with "Light" selected the device is still added, but no light entity is created, only the supporting entities such as reboot and time zone.
- **The `-*` after the product name is the device model the product is for.** The `*` here is an ordinary model string, not a wildcard: the product profiles built in by Espressif all name `*` and are for devices whose model is `*`; a profile a vendor writes for a specific product names its own model here, for example `F1`.

When versions of the same product exist from several sources, the name is tagged **built-in**, **custom file**, or **saved**. Built-in products come from the `esp-weaver-profiles` PyPI package installed with the integration and work offline.

### 4. Select device

ESP-Weaver searches the local network for devices that have local control enabled and have not been added yet, and lists them in two groups:

- Devices that advertise a model over mDNS, where the model matches the selected product, are shown as "product name-model-number", for example `Lightbulb-*-1`;
- Devices that do not advertise a model are shown as `Other device-1`, `Other device-2`.

A device that advertises a model other than the selected product's is not listed.

Whether a device advertises a model depends on its firmware. For the `led_light` example there are three cases:

| Firmware | `model` in the mDNS TXT record | Shown under "Lightbulb-\*" as |
|---|---|---|
| The prebuilt firmware from the Evaluation Hub | No such entry | **Other device-1**; can be added |
| Self-built firmware with the `model` TXT record, with the model set to `*` in the code | `*` | **Lightbulb-\*-1**; can be added |
| Self-built firmware with the `model` TXT record, with no model set | The project name, `led_light` | Not listed; the wizard reports that no device matches the selected product |

If you follow this guide, your board is shown as **Other device-1**. Select it. This is expected and does not mean that the selected product does not match. What to do in the third case is described under [Next steps](#next-steps).

![Add wizard page 4: the device list showing both Lightbulb-*-1 (model advertised) and Other device-1 (no model advertised)](figures/ui_png/ui-wizard-device-list-other-device-en.png)

The names in the list do not include the node ID or the IP address. If several devices on the local network have not been added yet, power off the others first and keep only the one you want to add.

### 5. Enter PoP

Enter the local control PoP noted in step 3 and select **Submit**. The hint on the page points to the node details page of the ESP RainMaker Apps, which shows the same value as the console log. If the firmware has no security enabled, the wizard skips this page automatically.

![Add wizard page 5: enter the local control PoP](figures/ui_png/ui-wizard-enter-pop-en.png)

If the PoP is correct, ESP-Weaver completes the secure handshake, reads the device information, and creates the entities, and the last page, "Name and assign", opens. Here you can change the device name and choose an area for the device, then select **Finish**.

![Last page of adding a device, Name and assign: the device name is Light and the area is 卧室](figures/ui_png/ui-wizard-name-and-assign-en.png)

## Step 6: Verify the entities

Go to **Settings** → **Devices & services** → **ESP-Weaver** and select the device `Light` to open the device page.

The `led_light` example creates 6 entities:

| Entity | Entity ID (example) | Description |
|---|---|---|
| Lightbulb | `light.wo_shi_light_lightbulb` | On/off, brightness, color |
| Reboot | `button.wo_shi_light_reboot` | Restarts the board |
| Wi-Fi Reset | `button.wo_shi_light_wi_fi_reset` | Clears the Wi-Fi configuration; the board must be provisioned again afterwards |
| Factory Reset | `button.wo_shi_light_factory_reset` | Resets the board to factory settings; see the warning below |
| Timezone | `text.wo_shi_light_timezone` | Device time zone |
| Timezone (POSIX) | `text.wo_shi_light_timezone_posix` | Device time zone in POSIX format |

An entity ID consists of the area name, the device name, and the entity name. In the table, the device keeps the firmware's default name `Light` and is in an area named "卧室" (Bedroom); Home Assistant converts Chinese names to pinyin, hence `wo_shi`. Both are set on the "Name and assign" page. With a different area, that part changes accordingly; if no area is chosen for the device, or on earlier Home Assistant versions, the entity ID contains no area name, for example `light.light_lightbulb`. To see the actual entity ID, select the entity and look at "Entity ID" in its settings. Replace the entity IDs in the examples below with your own.

> [!WARNING]
> Press **Factory Reset** only when a factory reset is intended. A factory reset erases the board's provisioning data and regenerates the local control PoP. Afterwards you have to provision the board again, read the new PoP, delete the old device in Home Assistant, and add it again.

You can confirm that the device is connected in three ways:

1. **Control it from the UI**: in the "Controls" section of the device page, toggle the lightbulb. The LED on the board should switch immediately. Select the lightbulb's name to adjust brightness and color. On a board without an on-board LED, check the web console for a log line starting with `Received write request via`.
2. **Perform an action**: go to **Settings** → **Tools** → **Actions**, switch to YAML mode, and run:

   ```yaml
   action: light.turn_on
   target:
     entity_id: light.wo_shi_light_lightbulb
   data:
     brightness_pct: 60
     hs_color: [200, 80]
   ```

   The LED on the board should turn blue.
3. **Check the reverse direction**: turn the light off in the ESP RainMaker Apps. The state in Home Assistant changes to off within a minute. For the reason behind the delay, see [How state is updated](#how-state-is-updated).

Once verified, use it like any other Home Assistant entity, for example on a dashboard or in an automation:

```yaml
alias: Lights on at sunset
triggers:
  - trigger: sun
    event: sunset
actions:
  - action: light.turn_on
    target:
      entity_id: light.wo_shi_light_lightbulb
```

## How it works and its limits

### Local communication

Device discovery, control, and state reading all happen on the local network. If the internet connection is lost, you can continue to control the device as long as the local network between Home Assistant and the device is available.

ESP-Weaver does not replace the ESP RainMaker Apps: the device stays connected to the RainMaker cloud, and remote control in the apps keeps working. Firmware updates and RainMaker scenes are outside the scope of ESP-Weaver and are still handled on the RainMaker side.

### How state is updated

RainMaker firmware does not push state to Home Assistant. ESP-Weaver polls for it, reading the state every 60 seconds. As a result:

- Commands sent from Home Assistant reach the device immediately; if the device refuses a command or does not receive it, Home Assistant reports an error and reads the device's actual state back at once;
- State changes made elsewhere, such as from the ESP RainMaker Apps or a button on the device, can take up to about a minute to appear in Home Assistant. Keep this delay in mind when writing automations that depend on the device state.

### Using it alongside the ESP RainMaker Apps

A device keeps only one local control session at a time. When the phone is on the same local network as the device, the ESP RainMaker Apps control the device over local control, which takes the session away from Home Assistant; Home Assistant opens it again on its next action or poll. Both sides can be used as usual. ESP-Weaver handles this as follows:

- While the session is taken over, the entities stay available and do not flicker to "Unavailable";
- An action sent from Home Assistant in that time is not lost: ESP-Weaver reopens the session first and then sends it. The action takes one to two seconds to take effect, and the displayed state may briefly revert once during that time;
- If the session cannot be reopened, the action reports an error. The entities do not become unavailable at once because of it; they are shown as unavailable only if the device is still not reached 5 seconds after the connection was lost.

### Going offline and reconnecting

| Situation | What happens |
|---|---|
| The device loses power or its network | ESP-Weaver notices at the next poll or action, so within about a minute at the latest; if the device is still not reached 5 seconds after that, its entities are shown as unavailable |
| The connection is interrupted briefly and is back within 5 seconds | The entities stay available throughout, and "Unavailable" does not appear in the state history |
| The device comes back online | Once reconnected to Wi-Fi, the device announces itself on the local network; ESP-Weaver reconnects as soon as it receives the announcement, and the entities are usually available again within a few seconds |
| The device stays offline for a long time | ESP-Weaver keeps retrying: once immediately when the loss is noticed, then at intervals of 1, 2, 4, 8, 16 and 30 seconds, and the whole sequence again with every poll |
| The device's IP address changes | ESP-Weaver gets the new address through mDNS; no manual action is needed |

### Changing the product profile

A device can switch to a different product profile after it has been added, for example after you edit and upload your own profile. Go to **Settings** → **Devices & services** → **ESP-Weaver**, select the gear icon (**Configure**) on the entry row for the device, and select the manufacturer and product again. This entry point is on the ESP-Weaver integration page, not on the device page. Changing the product recreates the device's entities; entities that exist in both the old and the new product keep their entity ID and history.

![ESP-Weaver integration page: the gear icon on the device entry row is the Configure entry point](figures/ui_png/ui-integration-entry-configure-en.png)

![The Change product dialog opened from the gear icon, showing the current product and asking for the manufacturer again](figures/ui_png/ui-change-product-en.png)

For a device that advertised a model when it was added, if the selected product's model differs from the model the device reports, a "Product does not match" page lists the selected product and the device model. The product is not changed: select **Submit** to choose again, or close the dialog to keep the current product. A device added as Other device is not checked for its model. The product in the screenshot, "Lightbulb A1", is a custom profile uploaded for the illustration.

![The Product does not match page, showing the selected product and the device model; the product is not changed](figures/ui_png/ui-product-mismatch-en.png)

### Product profile updates

A device is bound to the version of the product profile that was current when it was added. When a new version of the profile is available, Home Assistant shows a notice that names the product under **Settings** → **System** → **Repairs**, for example "Product update available for Lightbulb". Opening it lists every device that uses the product, with each device's entity count before and after the update; the update is applied to those devices only after you confirm it.

## Troubleshooting

### No serial port appears after clicking "Connect" on the website

- Make sure you are using Chrome or Edge.
- Make sure the USB cable is a data cable, not a charge-only cable.
- Close other programs that are holding the serial port, such as a serial terminal, an IDE's serial monitor, or `idf.py monitor`.
- On Linux, make sure your user has permission to access the serial device (usually by being in the `dialout` group).

### The log line with `POP` cannot be found in the console

- The line is printed only after the board has connected to Wi-Fi. It does not appear before provisioning is finished; complete [step 2](#step-2-provision-the-board) first.
- If the log was cleared or has scrolled away, click **Reset** on the page; the line is printed again once the board reconnects to Wi-Fi.
- Search the console for `Reporting params` or `Local Control` to locate it quickly.

### The ESP-Weaver integration cannot be found

- After a manual or HACS installation, Home Assistant must be restarted.
- Make sure the Home Assistant version is 2026.11.0 or later.
- For a manual installation, make sure the directory layout is `<config directory>/custom_components/esp_weaver/manifest.json`, without an extra nested directory.
- If adding the repository fails in the Marketplace, make sure the Home Assistant host can reach GitHub. You can also switch the download source under **Download source** in the menu in the upper-right corner of the Marketplace.

### The product is not in the product list

- Make sure the manufacturer selected on the previous page is **Espressif**.
- The `led_light` example uses the built-in product "Lightbulb-\*", which is installed via the `esp-weaver-profiles` package and does not depend on the network. For custom products, make sure the profile YAML file is placed in `<config>/esp_weaver/` or uploaded on the first step of the setup flow.

### No devices in the device list

If the wizard reports that no devices were found, Home Assistant has not received the device's mDNS advertisement. Check in this order:

1. **Is the device online?** Make sure the device is shown as online in the ESP RainMaker Apps and that the web console does not show the board reconnecting to Wi-Fi repeatedly.
2. **Is the device advertising?** Run [the mDNS query from step 3](#optional-check-that-the-device-is-advertising-on-the-local-network) on a computer on the same local network. If nothing is found, the problem is on the device or router side: check whether the router has AP isolation enabled and whether the board is connected to a guest network.
3. **Is Home Assistant on the same segment?** If the computer finds the device but Home Assistant does not, the problem is in Home Assistant's network setup: check whether the virtual machine is in bridged mode, whether the Docker container uses `--network=host`, and whether Home Assistant and the board are on different VLANs.
4. **Has the device already been added?** Devices that have been added are not listed again; in that case the wizard reports that all discovered devices have already been added.

If the wizard reports that devices were found but none match the selected product, the device advertises a model, and it is not the selected product's. First make sure the right product was selected. If it was, the cause is in the firmware: firmware with the `model` TXT record that sets no model advertises its project name (`led_light`), which is not a built-in product's model `*`; see [Next steps](#next-steps) for what to do.

### "The PoP is invalid"

- Make sure you entered the `POP` under `"Local Control"`, not the provisioning PoP.
- Make sure there are no extra spaces and that the letter case matches the log.
- After a factory reset, the local control PoP is regenerated; provision the board again and read the new value from the console.
- If there are several devices on the local network, make sure the device you selected is the one you read the PoP from.

### The wizard shows "Product does not match"

For a device that advertised a model, ESP-Weaver checks the selected product once more after connecting, against the model the device reports. If they differ, the "Product does not match" page lists the selected product and the device model, and the device is not added. Select **Submit** to choose another product. A device listed as Other device is not checked for its model, so this page does not appear when you follow this guide; it usually appears when you use a product profile you wrote yourself and its `model` differs from the firmware.

### Entities missing after adding

Entities are determined by the product profile together with the parameters the device actually reports: a parameter declared in the profile but not reported by the device creates no entity, and if a device type or parameter name differs from the profile, the entity is not created either. The UI reports no error; the entities left out are written to the log: a device type that no profile declares and a parameter that conflicts with the profile appear at the default log level, the rest appear only after debug logging is enabled (see [Debug logs and diagnostics](#debug-logs-and-diagnostics)). If the lightbulb entity is missing for the `led_light` example, the product was usually set to "Light"; change it to "Lightbulb-\*" as described in [Changing the product profile](#changing-the-product-profile).

### Device offline or entities unavailable

Make sure the board is powered on and connected to Wi-Fi. ESP-Weaver reconnects automatically; once the device recovers, the entities are usually available again within a few seconds, and within about a minute at the latest. The process is described under [Going offline and reconnecting](#going-offline-and-reconnecting). If they do not recover for a long time, look at the board's log in the web console to make sure it is not restarting repeatedly or failing to connect to Wi-Fi.

If an action reports that the device could not be reached, ESP-Weaver tried to reopen the connection and still did not reach the device. The integration keeps reconnecting, and the entities are shown as unavailable only if the device is still not reached 5 seconds after the connection was lost; check the device as described above.

### Debug logs and diagnostics

If none of the above locates the problem, turn on debug logging for ESP-Weaver. Click **Enable debug logging** on the ESP-Weaver integration page (**Settings** → **Devices & services** → **ESP-Weaver**), or go to **Settings** → **Tools** → **Actions**, switch to YAML mode, and run:

```yaml
action: logger.set_level
data:
  custom_components.esp_weaver: debug
  aioespweaver: debug
```

The setting takes effect immediately and is lost when Home Assistant restarts. View the log under **Settings** → **System** → **Logs**.

**⋮** → **Download diagnostics** in the "Device info" card of the device page exports the node configuration the device reports and the product profile it is bound to. When you [report an issue](https://github.com/espressif/esp_weaver/issues) on GitHub, attach the debug log and this diagnostics file.

## Next steps

After the `led_light` example works, you can continue with the following:

- **Add firmware you build yourself.** ESP-Weaver requires the firmware to have RainMaker local control enabled, that is, `CONFIG_ESP_RMAKER_LOCAL_CTRL_AUTO_ENABLE=y`. The `led_light` example in the [esp-rainmaker repository](https://github.com/espressif/esp-rainmaker) already enables it in `sdkconfig.defaults`; check the option yourself for other firmware.

  Also pay attention to the model. The built-in products are for devices whose model is `*`, and the example sets no model. With firmware that has the `model` TXT record, a device that sets no model advertises its project name (`led_light`) and is not listed under the built-in products. In that case add one line to the example's `app_main()`, after `esp_rmaker_node_init()` and before `esp_rmaker_start()`:

  ```c
  esp_rmaker_node_add_model(node, "*");
  ```

  Firmware without the `model` TXT record needs no change; the device is listed as Other device. See [Setting the Model](../README.md#setting-the-model) in the README.
- **Add an ESP RainMaker Neo device.** Once the [ESP RainMaker Neo](https://github.com/espressif/esp-rainmaker-neo-firmware) firmware has started Neo's local control service, the device advertises `_esp_rmaker_ctrl._tcp` (use this service name in the mDNS query above), and it is added in the same steps as in this guide. ESP-Weaver distinguishes the two kinds of firmware by the service the device advertises and uses the matching set of built-in products; no additional selection is needed in the wizard. Two things differ once the device is added: the reset button on the device page is "Network Reset" instead of "Wi-Fi Reset", and with firmware configured for Security 1 without a PoP the wizard skips the PoP page.
- **Write a product profile for your own product.** For how the firmware, the node configuration, and the product profile correspond, see [ESP-Weaver: Product Profile and Firmware Mapping](esp_weaver_product_profile_and_firmware_mapping.md); for writing one from scratch, see [Developing a product profile: from firmware to Home Assistant](developing_a_product_profile.md).
- **Learn the details of product profiles.** How the product list is assembled, how an edit takes effect and what each field means are covered in [Device profiles in detail](device_profiles_in_detail.md).

## Resources

- [ESP-Weaver repository](https://github.com/espressif/esp_weaver)
- [ESP-Weaver README](../README.md)
- [ESP-Weaver product profile repository](https://github.com/espressif/esp-weaver-profiles)
- [ESP RainMaker firmware repository](https://github.com/espressif/esp-rainmaker)
- [ESP RainMaker Neo firmware repository](https://github.com/espressif/esp-rainmaker-neo-firmware)
- [ESP RainMaker Evaluation Hub: Light (led_light) example](https://evaluation.rainmaker.espressif.com/en/specs?id=RainMaker_led_light)
- [Issue tracker](https://github.com/espressif/esp_weaver/issues)
