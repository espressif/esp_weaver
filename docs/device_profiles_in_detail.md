# Device profiles in detail

[中文](device_profiles_in_detail_zh.md)

This document describes how the integration handles a product profile: how
the list is assembled, how a device is bound, how an edit takes effect,
the effect of changing each field, and troubleshooting by symptom. It is the
reference to consult once a first profile exists. Writing that first
profile - what to check on the firmware side, a complete worked example,
and the first test - is covered in
[Developing a product profile](developing_a_product_profile.md).

Every ESP-Weaver device is bound to **one product profile**: a YAML file that
states, for every device type the product reports, which Home Assistant entities
it maps to. When a device is added, the user selects the vendor and then the product from a
list; from then on the device is resolved against that one file only.
Files are never merged or overridden, and there is no fallback to another file.

This guide assumes the integration is installed and the device can be
discovered; installation and discovery problems are covered in the
[README](../README.md). Changing an entity's displayed name requires no
profile; see
[An entity exists but is not as expected](#an-entity-exists-but-is-not-as-expected).

## Authoring a profile

The full procedure for a first profile - what to check on the firmware
side, how to copy an existing definition and edit it to match - is in
[Developing a product profile](developing_a_product_profile.md). What follows
here is how the integration uses such a file.

## File structure

The canonical specification of this file format is in the profile
repository, in [Profile format](https://github.com/espressif/esp-weaver-profiles/blob/master/docs/profile_format.md):
field rules, language codes, the content hash and the index. This section
is a summary; the rest of this guide describes how the integration
uses such a file.

A complete, working file - the same example as in
[Developing a product profile](developing_a_product_profile.md#complete-example),
for a dimmable bulb whose firmware reports model `L3`:

```yaml
version: 1
vendor: acme
vendor_label: "Acme"
vendor_labels:
  zh-Hans: "Acme"
product: bulb
product_label: "Acme dimmable bulb"
product_labels:
  zh-Hans: "Acme 调光灯"
model: "L3"
devices:
  - type: esp.device.lightbulb        # the device type the firmware declares
    entities:
      - platform: light
        name: "Lightbulb"
        key: lightbulb
        attributes:
          state:                       # the light's switch, from Power
            param: "Power"
            data_type: bool
            properties: [read, write]
      - platform: number               # the custom parameter, as a slider
        name: "Light Intensity"
        key: light_intensity
        attributes:
          value:
            param: "Intensity"
            data_type: int
            properties: [read, write]
            bounds: { min: 0, max: 100, step: 1 }
```

`services:` (optional, same block structure) is not used in this example;
see below. A device block may also carry a `name:` that restricts it to one
device instance name.

- **`version: 1`**: the file is rejected when it is missing or different.
- **`vendor` / `product`** are required and together form the product ID,
  `acme/bulb`, which is how the product appears in the list, in diagnostics and
  in a device's binding. Nothing is derived from the file's name or folder, so a
  file keeps its identity wherever it is placed and however it is renamed; a file
  missing either key is rejected and reported as a repair.
- **`product_label`** is the default name shown in the list; the ID is shown
  when absent. Optional **`product_labels`** entries replace it when their
  language matches Home Assistant's configured language (a regional tag
  such as `en-GB` uses the base language's entry), and otherwise fall
  back to `product_label`. Keys must be language codes Home Assistant
  reports (such as `en`, `zh-Hans` or `zh-Hant`); any other key, such as
  `en-Hans`, is rejected by validation, since it would match no user.
- **`vendor_label`** and **`vendor_labels`** provide the corresponding display
  names for the stable, case-sensitive `vendor` ID.
- **`model`** is required: the model the product's devices report
  (`esp_rmaker_node_add_model`), compared byte for byte. `"L3"` matches devices
  reporting `L3` and no other, which is what distinguishes two lights of one vendor; it follows the name in the list (`Acme dimmable bulb-L3`) and is the
  device page's model ID. Espressif's per-type reference profiles declare `"*"`,
  and are for devices whose firmware reports `*`, that is, devices built on the
  reference firmware. A vendor's device is listed under the vendor's own
  product, never under a reference one. An empty string is rejected.

  Omitting the key is an error, so every file states the model it is for. No field
  in the file lets the integration choose on the user's behalf: which product a device
  is bound to is decided in the list, by the user alone.
- **`devices:`** declares every **device** type the product reports, the
  `esp.device.*` entries of the node's `devices[]`. One `(type, name)` pair may
  appear only once per file.
- **`services:`** declares **service** types, the `esp.service.*` entries of the
  node's `services[]`. The ten shared RainMaker services (`ota`, `time`,
  `schedule`, `scenes`, `system`, `local_control`, `connectivity`, `groups`,
  `rmaker-controller`, `rmaker-user-auth`) come from the built-in
  `device_profiles/service_layer.yaml`, so a product profile need not repeat them; a
  type it does declare replaces the built-in one. The layer only supplements the
  profile: only the types the product does not declare are taken from the layer.

`devices:` and `services:` are two independent lookup tables: a service type
written under `devices:` raises no error and never matches.

## Reusing an existing definition

The built-in files and how to copy their blocks by device type are covered
in the [development guide](developing_a_product_profile.md#writing-a-profile).

## Matching the firmware

How firmware and profile correspond item by item - model, device type,
instance name, parameter names and parameter shapes - is covered in the
development guide under
[Firmware-side checklist](developing_a_product_profile.md#firmware-side-checklist)
and [Complete example](developing_a_product_profile.md#complete-example).

## Placement and selection

### Placing the file

Place your own profiles in the `esp_weaver/` folder of the configuration
directory, which over Samba is `\\homeassistant\config\esp_weaver\`. A file may be placed
directly in that folder or in a subfolder; file names and subfolder names have no meaning, and
the file's own `vendor` and `product` determine where it is listed. Create the folder if it
does not exist; both `.yaml` and `.yml` are accepted. The folder is outside the integration,
so an upgrade does not overwrite it.

Folders matter in one case only: a product that needs one file for ESP RainMaker devices and
another for ESP RainMaker Neo devices. Follow the repository's layout and place the two files in
`classic/` and `neo/` under the vendor's folder:

```text
esp_weaver/
  acme/
    classic/plug.yaml    for ESP RainMaker devices only
    neo/plug.yaml        for ESP RainMaker Neo devices only
```

`classic/` and `neo/` have this effect only under a vendor's folder; a file directly under
`esp_weaver/classic/` or `esp_weaver/neo/` is for devices of both SDKs.

There are three equivalent methods, which differ only in the access they require:

| Method | Steps |
|--------|-------|
| **Place the file directly** | Use Samba or the File Editor app on Home Assistant OS, or copy the file on Core. Access on each platform is described in the next section |
| **Upload** (browser only) | **Settings** → **Devices & services** → **Add integration** → **ESP-Weaver**; on the first step, select the file and submit. It is saved into `esp_weaver/` under its own name and appears in the list that follows. Select "Replace an existing file with the same name" when uploading an edited file again |
| **Download from a link** (the profile is published, and at least one device exists) | **Settings** → **Tools** → **Actions** → `esp_weaver.reload` → fill in `url` → run. Select `overwrite` for an update |

Placing a file only **adds it to the list**. It changes no device that has
already been added.

### Choosing when adding a device

Before looking for devices, the flow asks for the product: the vendor
first, then one of that vendor's products. The product is
your choice; the device need not be connected first. Together the two
steps list **every file** found in four sources:

| Source | Marked in the list as | Where | Notes |
|--------|-----------------------|-------|-------|
| Built-in | `built-in` | `custom_components/esp_weaver/device_profiles/espressif/` (`classic/` and `neo/`) | Installed with the integration; always available. A copy of the repository's `vendors/espressif/` taken at packaging time; while the two are identical, each Espressif product is one line |
| Your folder | `custom file` | `<config>/esp_weaver/` | Files you placed |
| Cached | `saved` | `.storage/esp_weaver.profiles` | The copy a device was bound to, kept so it resolves offline; may be older than the file it came from |
| Repository | `online` | [`espressif/esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles) on GitHub, read over HTTPS | A local copy under `.storage/esp_weaver.repository`, in two layers. The index (one entry per product, a few hundred bytes each) is fetched when the list opens, and the copy's listing is updated to match it. A file is downloaded only when its product is selected, unless the copy already holds it with the hash given in the index, in which case nothing is fetched. A product already held is downloaded again by a refresh only when the index shows that its hash has changed, which is what raises the update repair for the devices bound to it. Each download is validated and its hash checked against the index. When the repository cannot be reached, the copy is listed as last synced and the list states this at the top; a product that has been downloaded once remains selectable offline, while a product never downloaded is rejected offline with "The selected product could not be loaded. Check the network connection or select another product." |

**Step one: the vendor.** A list of vendor names, one per vendor with a
profile. A file is listed under the `vendor` it declares, wherever it is located.

**Step two: that vendor's products.** Each entry is the product's name and its
model (`product_label` and `model` joined by a hyphen, for example `Light-A10`), which is the information printed on the product packaging. The
device type and the product category are not
shown, and neither is the source of the file, as long as the product has
only one source. The name is shown in the interface language (the
translation in `product_labels` where there is one) and the model as it is
written. Espressif's built-in products all declare the model `*`; its list of
35 products begins:

```
Light-*
Lightbulb-*
Air conditioner-*
Humidifier-*
Switch-*
Temperature sensor-*
...
```

Copies of a product that are identical (same name, same mapping) are shown as one
line, wherever they are located: the built-in Espressif profiles and the
repository's, a file you copied into your folder unchanged, and the copy kept
from a device's binding while its original is unchanged. The copies do not differ,
so the first in source order represents all of them (your folder,
then built-in, then cached, then repository).

A product held in more than one **version** is listed once per version, and
each of those lines is labelled with the source of its version -
`built-in`, `custom file`, `saved`, `online` - so that you can select between them.
The integration does not choose for you, and no path or hash is shown, since the label is
sufficient to distinguish the versions. Lines of products with one version carry no label, regardless of
the other products. For example, a vendor with built-in files, a file of yours describing the same
product differently, and a repository whose `humidifier.yaml` has changed
since this version of the integration was packaged is listed as follows:

```
Lightbulb-*
Humidifier-*  [built-in]
Humidifier-*  [online]
Switch-*  [custom file]
Switch-*  [built-in]
```

While the repository is read from a pull request, its lines are labelled accordingly instead
of `online` - `Switch-*  [pull request #123]` - which is the line the pull
request's author looks for. Reading from a pull request is not available
in this release; see [Publishing to the repository](#publishing-to-the-repository).

Further information is added only when two lines would still be identical: two of
your files naming the same `vendor` and `product` but mapping it differently
get their file name, two cached copies of one product their hash, and two
different products that share a `product_label` and `model` their file:

```
Light-A10  [custom file: hall.yaml]
Light-A10  [custom file: porch.yaml]
```

Once a device has been added, the product it was bound to is kept as a cached
copy. While the original is unchanged, the list is the same as before; when the
original has changed, the copy the device is still bound to is shown as a second
line:

```
Light-*
Lightbulb-*  [built-in]
Lightbulb-*  [saved]
```

The list is ordered by category, so that similar products are adjacent: Lighting (light),
Climate (climate, fan, humidifier, water_heater), Covers & valves (cover,
valve), Security (lock, alarm_control_panel, siren), Media (media_player,
remote), Cleaning (vacuum, lawn_mower), Switches & outlets (switch), Sensors
(sensor, binary_sensor, event), Multi-device, Other. The category is not a field
of the file and is not shown; it is derived from the `platform` of the product's
entities, taking the first match in that order.

Neither step chooses for you or preselects: a product present in two versions
is listed twice, and each such entry is labelled with its source so that the two
can be distinguished; only identical copies are merged into one line. Both
fields filter as you type, on the text the list shows, so
`lightbulb` finds the first entry above. Typed text is not itself a selection; an
entry must be selected from the filtered list.

With the product selected, the flow continues with discovery and the PoP. This
release offers local control only, so there is no step for choosing how to
reach the device.

**Local discovery lists only that product's devices.** The firmware advertises
its model in its mDNS TXT record (`model`, the value set by
`esp_rmaker_node_add_model`), which the integration can read before any handshake. Firmware that set
no model advertises its project name. (The record also carries `type`, the node type given to
`esp_rmaker_node_init`; it is not used.) The devices on the network are filtered
to those the selected product is for, so the user does not have to determine
which device that is. Two items are checked, before the device is connected and
again afterwards:

- **SDK**: the two RainMaker SDKs report some parameters differently
  (`Light Mode` is 0-2 on ESP RainMaker and 1-2 on ESP RainMaker Neo), and a
  profile must state exactly what the device reports. Espressif's built-in
  products therefore each have two files, `classic/fan.yaml` for ESP RainMaker
  devices and `neo/fan.yaml` for ESP RainMaker Neo devices. The two files
  are one product - same ID (`espressif/fan`), same name - and the product
  list shows one line, `Fan-*`; selecting it downloads both. The SDK a device
  is built on is determined by the mDNS service it advertises,
  `_esp_local_ctrl._tcp` or `_esp_rmaker_ctrl._tcp`; devices of both are
  scanned for, and the selected device is checked against, and bound to, the
  product's file for its SDK, the one in that SDK's directory. Every file in
  the repository is in one of the two directories. A file of yours applies to
  both, unless you placed it under `classic/` or `neo/` in the same way. A
  product with a file for one SDK only lists that SDK's devices.
- **Model**: the device's model must be the one the product declares, byte
  for byte. A product declaring `A1` is for that model and no other, which is
  what distinguishes a vendor's two lightbulbs (`A1`, `A2`). `"*"` is a
  model like any other: Espressif's reference profiles declare it, and are for
  devices whose firmware reports it. Firmware that set no model reports its
  project name, and is not listed under them.

Device types are not part of these rules. They are resolved once the device is
connected and its configuration read, entity by entity: a device type the
product declares but the device lacks creates no entity, and a device type the
device reports but the product does not declare is named in the log as one
the product does not declare.

Each line is the product's name and model, numbered - `Light-A1-1`,
`Light-A1-2`. Neither the node ID, the address, the security level nor the
SDK is shown; none of them helps the user identify a physical device.
The integration keeps track of the SDK of each line internally.

**Firmware that advertises no `model`** - ESP RainMaker or ESP RainMaker Neo
firmware without the `model` TXT record - cannot be identified from its
record, and is listed after the other devices as `Other device-<n>`;
it is checked once it is connected. The rule is the same for both
SDKs: an ESP RainMaker Neo device whose record carries `model` is listed under its
product and checked against that model like any other device. When no device on the network advertises
the product's model and none omits the model, the flow ends and states how many
devices were found.

Once the
device is connected and its configuration read, the same rule is applied
again to `info.model` in it: the TXT record is only a brief description of the device, while the
configuration is the complete one. A device that advertised no model is not
checked, either now or when its product is changed later: such firmware reports its project
name as `info.model`, which does not identify the product. A device
that does not match is **not added**; the flow states what the device reported and
what the product requires, and the only option is to select another product. A device that matches
is bound immediately. How many entities the product creates, which it cannot create
because a parameter is missing, and which device types and services it does not declare
are written to the log once debug logging is enabled.

Home Assistant's dialogs have no back button, so every form with a step
before it ends with an **Action** dropdown offering **Next** and
**Previous**, set to **Next** by default: the vendor list returns to the import step, the product list to the vendor list,
the device list to the product list, and the PoP form to the device list. After returning from
the device list, the network is scanned again when a product is selected.

A device takes the name its firmware reports: the value of its `Name`
parameter (for example "Living room light", set in the ESP RainMaker Apps), or the name it is
declared under (`Light`). A node of several devices uses the node's own name. A
name advertised over mDNS is used only when the node provides no name; when
neither exists, the device is named `Other device` and can be renamed on its page. The name
never contains a vendor's name, since the products come from many vendors, nor the
node ID.

The device page shows two kinds of information side by side: the product the device is bound to
in Home Assistant, and what the device itself reports. Manufacturer and model are the bound product's
vendor display name (`vendor_label`, or its translation in `vendor_labels`
for the interface language) and `product_label` - `Espressif` and
`Lightbulb` for a built-in profile -
written when the device is added and rewritten when its product is changed;
the device list filters by manufacturer. The serial number (the node ID),
the firmware version (`info.fw_version`) and the model ID are the device's
own. The model ID is `info.model` when the firmware advertised a model in
mDNS - even if that deliberately equals the project name - except that the
reference firmware's generic `*` identifies no particular hardware and is
left blank. A device reporting `A2` while bound to the `A1` product shows
`Desk lamp (A2)`, so a mismatch after an OTA is visible on the page. The
device name is not changed.

A device that is reached but does not report its configuration cannot be
compared against anything, so the flow ends there and states the reason. **The device
is not added**, and nothing is bound on its behalf; add it again once it is
online.

### Switching a device already added

**Settings** → **Devices & services** → **ESP-Weaver** → the device →
**Configure**. The vendor and product steps are the same as when adding a device, with the
product the device is bound to shown at the top as **Current product**. Confirming reloads the device and rebuilds its entities from the new
product; entities whose `key` is unchanged keep their entity ID and history.

### Reaching the configuration directory

On a Raspberry Pi or other Home Assistant OS device the configuration
directory is the `config` Samba share (internally `/config`), and the profile
folder is `esp_weaver/` under it. Connecting to that share from Windows,
macOS or Linux is described in the README under
[Samba Share installation](../README.md#option-3-samba-share-home-assistant-ossupervised);
it is not repeated here.

Without Samba, the **File Editor** app creates and edits files in the
browser on any platform, and with the SSH app a file can be copied directly:

```bash
scp plug.yaml root@homeassistant:/config/esp_weaver/acme/
```

The App store exists only on Home Assistant OS and Supervised; Container
and Core installations access the configuration directory on the host
directly, or use upload or download.

## How an edit takes effect

A device is bound to **the file content at the moment it was confirmed**,
identified by a content hash and kept as a copy under `.storage`, not to a file
path. Editing, deleting or replacing the file afterwards, or the repository
publishing a new version, changes no device by itself. This is by design: a
working device must not change because of a change made elsewhere.

After a file changes, the integration re-reads the folders and compares on
start-up, when a device is added, when a Configure dialog is opened, and when
`esp_weaver.reload` runs. Where a product's content differs from what the
devices on it are bound to, a repair "Product update available for `<label>`" appears
under **Settings** → **System** → **Repairs**, naming every device on that
product. Opening it shows, per device, how many entities it has now and how
many it would have; confirming switches all of them to the new content together
and reloads them. If the repair is not confirmed, nothing changes.

`esp_weaver.reload` therefore no longer rewrites entities directly. It re-reads
the folders, refreshes the repository copy and the repairs above, and reloads
every device, each still resolving against its own binding. Leave the three
fields empty; with `url` it downloads the file first and then performs the same steps. **Settings**
→ **Tools** → **YAML** → **All YAML configuration** triggers the same
action.

Common mistakes:

| Mistake | Symptom | Fix |
|---------|---------|-----|
| The file was changed but the device was not | The device keeps the content it was bound to | Confirm the update under **Repairs**, or select the product again in the device's **Configure** dialog |
| Uploaded under a new name | Two entries appear once the two files differ, both marked `custom file` and each carrying its file name | Keep the name and select the replace option, or delete the old file |
| `overwrite` not enabled on the **Actions** page | Shown as selected but submitted as `false`; the file is reported as already existing | Turn on the field's enable switch first, then set the value; or write `overwrite: true` in YAML mode |
| Looking for `esp_weaver.reload` before any device exists | The action is not on the **Actions** page | It is registered when the first device is added; upload or place the file instead |
| The device is offline | Its entities stay as they are | Reload again once the device is online |

## Publishing to the repository

A product profile meant for many users can be submitted by pull request to
the profile repository, [`espressif/esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles) on GitHub, as
`vendors/<vendor>/classic/<product>.yaml` for ESP RainMaker devices or
`vendors/<vendor>/neo/<product>.yaml` for ESP RainMaker Neo devices; a product for both has a
file in each. The repository accepts no file directly under `vendors/<vendor>/`. Once merged,
every user sees it in the list when adding a device. The repository's README describes how to
submit a profile and what the review covers.

`index.json` at the repository root lists each product's ID, vendor and product
display names, `model`, path and content hash, generated by the repository's
own tooling (`tools/build_index.sh`, on `tools/profilelib/`), which
implements the same schema and content hash as the integration; the format
it validates against is the repository's
[Profile format](https://github.com/espressif/esp-weaver-profiles/blob/master/docs/profile_format.md).
What a vendor's pull request carries, what its CI checks, how the index is
regenerated and what review covers are described in the repository README and not
repeated here. The integration fetches the whole index and
never queries by model; it downloads a file only when its product is selected, and
again only when the index shows that the product's hash has changed, and the hash of each download must match
the index. Espressif's own
products are edited in the repository like any vendor's; the built-in copies
under `device_profiles/espressif/` are updated by maintainers when those
change. No CI syncs or compares the two trees (or the two copies of the
profile code) across the repositories; maintainers run
`tools/check_shipped_profiles.py` and `tools/check_profile_code_sync.py`
manually against a local checkout.

A pull request's files are prepared so they can be tried before the merge,
once the field below is enabled. Its CI
(`.github/workflows/profile_index.yml`) builds the pull request's own
`index.json` with the tool on each push and publishes it on the `ci-indexes`
branch of `espressif/esp-weaver-profiles` as `pr-<number>/index.json`, naming the fork
and commit it was built from; the directory is removed when the pull request
is closed. The integration can read that index in place of the published one:
it lists the pull request's products and downloads a product's file by the
named commit when it is selected, as with the published repository. A file rejected by CI
is rejected on the form with the same message. The choice is kept in
`.storage/esp_weaver.repository` and read again at each start,
`esp_weaver.reload` and each opening of the list; the list states at the top
which pull request and which commit it shows. The index is read through
GitHub's anonymous API, which allows 60 calls an hour, one per read; beyond that limit it is read as a raw
file, which may lag by a few minutes.

The field for this - the pull request number (`123`, `#123` or the URL),
on the first step of **Add device** - is not
shown in this release. The mechanism remains in place; the field is enabled
with `REPOSITORY_SOURCE_FIELD_ENABLED` in `const.py`. When enabled, it is prefilled with
the pull request currently followed, and clearing it returns to the published index.

## Further notes

### Lookup rules

Within a product profile an entry is identified by the **pair** `type` and
`name`. Under one `type` there may be several entries restricted to device
instance names and one entry without `name:`, the **default entry**. Resolving a
device looks first for an entry matching both `type` and `name`, then falls back
to the type's default entry. With only restricted entries, other devices of the
type have no mapping.

The lookup covers the bound file plus the built-in service layer, and no other
file.

### Effect of editing each field

| Field changed | Effect on existing entities |
|---------------|----------------------------|
| `name`, `icon`, `device_class`, `state_class`, `unit`, `display_precision`, `entity_category`, `auto_reset`, `alert`, `extra_attributes`, and under an attribute `param`, `bounds`, `scale`, `map`, `options`, `invert`, `properties`, `optional` | **Safe.** Entity ID, history and automation references are kept; only attributes or behaviour change |
| `key` or `platform` | **The entity is replaced.** `key` decides the `unique_id` and `platform` the entity's domain, so changing either deletes the entity and creates another: registry customisations and area assignment are lost |
| Deleting an entity block; changing `param` to a name the device does not report without `optional: true`; changing `platform` to `none`; changing `type`, `data_type`, `ui_type`, `properties`, `bounds`, `options` or `unit` to a value the device contradicts | **The entity disappears.** Parameter names are matched exactly, and a missing required attribute removes the whole entity |
| `model` | **An update.** The content hash covers `model` along with `devices` and `services` as written in the file (after the file validates), since it decides which devices the product is for; bound devices get a "Product update available" repair, and until they accept it they keep matching the old model. Schema defaults do not enter the hash |
| `product_label`, `product_labels`, `vendor_label`, `vendor_labels`, `vendor`, `product` | **Not an update.** Outside the content hash, so these never raise a repair. Changing `vendor` or `product` changes the product ID, which is a different product for the bound devices |

Do not change `key` once in use. Use `name` for the displayed name; several
devices of one type need no `key` change.

`entity_id` derives from the device and entity `name`, **not** from `key`: a
`key`-only change usually keeps the `entity_id`, and history follows. Only when
`name` changed too, or the old `entity_id` was not released in time, does the
new entity get another ID (`_2` appended) and dashboards and automations
referring to the old one break. Judge identity by `unique_id` in diagnostics,
not by the name shown.

### Several devices

**Devices of one product are bound to the same profile and each get their own
entities, without conflict.** Ten identical lamps share one
`esp.device.lightbulb` definition and one `key`.

**Device names are set in Home Assistant**, not in the profile. After renaming,
the front end shows "device name + entity name". That name is stored in Home
Assistant and is kept across reloads and restarts.

Only one case needs separate mappings within a profile: **device instances of
one type on one node that report different parameters.** Add `name:` to the
device block, matching the instance name in the firmware:

```yaml
version: 1
vendor: acme
vendor_label: "Acme"
vendor_labels:
  zh-Hans: "Acme"
product: dual_light
product_label: "Acme dual light"
product_labels:
  zh-Hans: "Acme 双灯"
model: "D2"
devices:
  - type: esp.device.lightbulb
    name: "Living Room Light"      # the instance name in the firmware, not the Home Assistant device name
    entities:
      - platform: light
        name: "Ceiling Light"
        key: light
        attributes:
          state: { param: "Power", data_type: bool, properties: [read, write] }

  - type: esp.device.lightbulb
    name: "Bedroom Light"
    entities:
      - platform: light
        name: "Bedside Light"
        key: light_bedroom
        attributes:
          state: { param: "Power2", data_type: bool, properties: [read, write] }
```

`name:` must match the instance name the firmware reports **verbatim, case
included**, that is the first argument of the call that created the device -
`esp_rmaker_device_create()`, or a standard device helper such as
`esp_rmaker_lightbulb_device_create()`. On a
mismatch the device falls back to the default entry with no error, or, when
there is none, has no entities and the log has a `no profile declares` warning. The reported instance name is `reported.name` in
diagnostics.

### Several files

Each file under `<config>/esp_weaver/` is an independent product. Files do not
affect one another; there is no load order and no file overrides another. Two
files declaring the same device type is normal: they are two products'
definitions, and the selected product is the one used.

Two files with the same ID (the same `vendor`/`product` in both) are both
listed as long as they differ, each labelled with its source and, where
the source is the same, with its file name; the selection is yours. A file of
yours with the same ID as a built-in product, such as
`esp_weaver/espressif/switch.yaml`, is listed next to it as `custom file`
once you have changed it; unchanged, it is the same line.

Deleting a file leaves the devices bound to it as they are; they keep the
content they were bound to. The file is no longer in the list, and no
update can reach those devices.

## Troubleshooting

### Look at what the device reports first

**Settings** → **Devices & services** → **ESP-Weaver** → the **⋮** menu of the
device's entry → **Download diagnostics**. (The download on the device page
has `profiles` but not `profile_files`.) The JSON is long; only the following parts are needed.

**`profile_files.binding`** is the product the device is bound to: ID, source
and content hash. **`profile_files.products`** lists every product
available with source, location and hash; **`profile_files.problems`** the files
that could not be read.

**`profiles.reported`** is what the device reports, to be compared with the
profile and the firmware:

```json
{
  "kind": "device",
  "name": "Light",
  "type": "esp.device.lightbulb",
  "params": ["Name", "Power", "Brightness", "Hue", "Saturation",
             "CCT", "Intensity", "Light Mode"]
}
```

**`profiles.registry.product`** is the product the device is resolved against, which
should equal `binding.id`. **`profiles.entities`** is the mapping in effect,
with `params` keyed by YAML attribute and valued by device parameter; against
`reported.params` it shows which parameters no entity uses yet.
**`profiles.skipped`** lists skipped entities with reasons, and the device
types the product does not declare.

### The profile has no effect

Check in this order:

1. **Which product the device is bound to.** `profile_files.binding.id` in
   diagnostics, or **Current product** at the top of the **Configure** dialog.
   Change the product there if it is not the intended one.
2. **Whether it is bound to the current content.** A device does not follow
   an edited file automatically; see [How an edit takes effect](#how-an-edit-takes-effect).
   Confirm a "Product update available" repair if there is one.
3. **Whether the file is in the list.** If adding a device or opening Configure
   does not show it, it was not read: check it is under `<config>/esp_weaver/`,
   ends in `.yaml`/`.yml` and does not start with `.`; then look under
   **Settings** → **System** → **Repairs**, where a file that failed validation
   is reported with the error.
4. **Whether the device type matches.** The log written when the product is
   selected names the device types the product does not declare, as does
   `profiles.skipped.device_types` in the diagnostics. Compare `type` with
   the firmware.
5. **Whether the top-level keys are correct.** Device types under `devices:`,
   service types under `services:`.
6. **Encoding.** The file must be UTF-8. A file saved again in a local code page by
   Windows Notepad is rejected as a whole and reported as `is not UTF-8 encoded`.
7. **Location.** A file in `custom_components/esp_weaver/device_profiles/` is
   read and listed but is overwritten on upgrade, and a repair reports this; move it
   to `<config>/esp_weaver/`.

### Some entities are not created

Most often a parameter name does not match. With debug logging enabled, the log
written when the product is selected names the entities that lack a parameter;
search for `is not created`:

```text
Node A1B2C3D4E5F6: 'Ceiling Light' of esp.device.lightbulb needs 'Power222',
which 'Light' does not report, so the entity is not created.
Parameter names are matched exactly
```

Either change `param` to the name the device reports, or mark the attribute
`optional: true` where not every device has the capability. Under one
`esp.device.lightbulb` type a dimmer reports `Brightness`, a colour lamp adds
`Hue` and `Saturation`, and an on/off lamp only `Power`, so every attribute
except `Power` should be `optional: true`.

**The profile and the device disagree about a parameter.** A written
`type`, `data_type`, `ui_type`, `properties`, `bounds`, `options` or `unit`
that differs from what the device reports causes the entity not to be created, with an error in the log, at the default log
level, that contains `the profile and the device disagree`. Correct the value
or leave the field out.

Without either log line there are two other causes:

**The device block's `name` does not match.** The device falls back to the
default entry and every entity the restricted entry would provide is missing,
with no log entry. Compare `reported.name` in diagnostics with `name:` verbatim.

**`platform` is not an implemented platform.** A typo, or a platform this
version does not implement, validates but is skipped when resolving, leaving only a debug-level log entry containing `is not implemented`. Valid values are under
[entity block](#entity-block).

### The device shows "Failed to set up" and every entity is unavailable

The integration page marks the device as failed, with the reason: the content
it is bound to is no longer stored, or it has no binding. A device resolves
against exactly the content confirmed when it was bound; when that content is not
available, neither a file of the same name nor a built-in product is substituted, since the entities they would build are not what you confirmed. Remove
the device and add it again, choosing its product; entities whose `key` is
unchanged keep their entity ID and history.

### The device has no entities at all

Search the log for `no profile declares`. The device reports a type the bound
product does not declare, and the line suggests the closest one: a typo in the
firmware, the wrong product selected, or a block missing from the profile.

```text
Node A1B2C3D4E5F6: no profile declares device type 'esp.device.lightbolb',
so 'Light' contributes no entities. Did you mean 'esp.device.lightbulb'?
```

### An entity exists but is not as expected

**The entity ID changed and the history is lost.** `key` or `platform` changed; see
[Effect of editing each field](#effect-of-editing-each-field). Restore the
value and update the binding, and the entity is restored under its old ID,
usually with its history.

**Changing `name` changed nothing on screen.** Two possibilities. The `key` has
a built-in translation, in which case the shown name comes from the translation
and `name` is only the fallback; every key the built-in profiles use is
translated, a key of your own is not; search
`custom_components/esp_weaver/translations/<language>.json` for
`entity.<platform>.<key>.name`. Or what you meant to change is the device name,
set from the device page's settings and unaffected by the profile. `name` also
decides a new entity's ID, but only when the entity is **first** created.

**An entity deleted from the YAML is still there.** Usually the last resolve
did not complete, because the device was offline or reported unexpected content. No
entity is removed when nothing was resolved. Reload once the device is
online.

### Verbose logging

Enabling debug logging, temporarily or permanently, is described in
the README under [Troubleshooting](../README.md#troubleshooting); it is not
repeated here. With debug logging enabled, search for the following log entries:
an entry containing `Profile catalog holds` gives the number of products read;
an entry containing `profiles resolved` lists the entity keys resolved; an entry beginning with
`Removing` reports the removal of an entity. The creation of an entity is logged by
Home Assistant itself, not by the integration: entries beginning with `Registered new`
come from the `homeassistant.helpers.entity_registry` logger at info level, so set that
logger to `info` in the same way to see them.

## Field reference

### Top level

The top-level fields - `version`, `vendor`, `vendor_label`,
`vendor_labels`, `product`, `product_label`, `product_labels`, `model`,
`devices` and `services` - are specified in the profile repository's
[Profile format](https://github.com/espressif/esp-weaver-profiles/blob/master/docs/profile_format.md),
which is the canonical text for their rules (the IDs, the language codes,
the model). They are not repeated here; this reference covers the blocks
below, whose fields the integration itself interprets.

### Device block

Blocks under `services:` have the same structure.

| Field | Required | Meaning |
|-------|----------|---------|
| `type` | yes | Device or service type as the firmware reports it, **exact match** |
| `name` | no | Applies only to the device instance of this name, **exact, case-sensitive**. Without it the block applies to every device of the type; see [Lookup rules](#lookup-rules) |
| `entities` | yes | Entity definitions |

### Entity block

| Field | Required | Meaning |
|-------|----------|---------|
| `platform` | yes | Home Assistant platform, see below. `none` marks a parameter that by design has no entity |
| `key` | yes | Entity identity, **must not be changed once set** |
| `name` | yes | Source of the entity ID, and the fallback display name |
| `attributes` | yes | Attribute name to device parameter, except for `platform: none` |
| `icon` | no | MDI icon |
| `device_class` | no | Device class |
| `state_class` | no | Statistics class, affects long-term statistics |
| `unit` | no | Unit. ESP RainMaker Neo firmware reports a `unit` on a parameter as well; where it does, for the parameter behind a `sensor`'s `state`, a `number`'s `value`, or a `climate`'s or `water_heater`'s `current_temperature` and `target_temperature`, it must be this unit, or the entity is not created: `celsius` is `°C`, `fahrenheit` `°F`, `kelvin` `K`, `lux` `lx`, `percent` `%`, `kpa` `kPa`, `degrees` `°`, `seconds` `s`, `minutes` `min`, `cubic_meters_per_hour` `m³/h`. A `climate` or `water_heater` that writes no unit is treated as °C. A device that reports no unit, or another name, is not compared |
| `display_precision` | no | Display precision, an integer ≥ 0 |
| `entity_category` | no | `config` or `diagnostic` |
| `extra_attributes` | no | Read-only extra attributes |
| `auto_reset` | no | Reset of a momentary state, `{ to, after }` both required, `after` in seconds |
| `alert` | no | Fires an `esp_weaver_alert` event when `attribute` enters one of `levels`, and another when it leaves; see [Alert events](#alert-events). `attribute` must be declared under this entity's `attributes` or `extra_attributes`, or the file fails validation |
| `threshold` | no | On a `number` only: `{ of, end }` names a sensor of the same device block and which end of its range (`min` or `max`) this number sets. The sensor fires an `esp_weaver_alert` event when its reading passes the number, and again when it comes back |

`platform` names one of 25 platforms: `alarm_control_panel`, `binary_sensor`,
`button`, `climate`, `cover`, `date`, `datetime`, `event`, `fan`, `humidifier`,
`lawn_mower`, `light`, `lock`, `media_player`, `number`, `remote`,
`select`, `sensor`, `siren`, `switch`, `text`, `time`, `vacuum`,
`valve`, `water_heater`; or it is `none`, for no entity. Other values validate but are skipped silently when
resolving; see [Some entities are not created](#some-entities-are-not-created).

### Alert events

Nothing in a profile makes the integration notify anyone. An `alert` block, or
a `threshold` on a number, makes the sensor fire an `esp_weaver_alert` event
on the Home Assistant event bus when the alert begins and another when it ends.
What happens next - a notification on a phone, a light turning on, or nothing - is decided by an
automation, in line with the Home Assistant design.

Every event carries:

| Field | Meaning |
|-------|---------|
| `kind` | `level` for an `alert` block, `threshold` for a threshold number |
| `active` | `true` when the alert begins, `false` when it ends |
| `node_id` | The device's node ID |
| `device` | The device's name |
| `entity_id` | The sensor's entity ID |
| `sensor` | The sensor's name in the profile |

An alert that begins also carries its wording, `title` and `message`, plus
`level` and `state` for `kind: level`, or `end` (`high` or `low`), `value`,
`threshold` and `unit` for `kind: threshold`. An alert that ends carries only
`level` or `end`.

The `title` and `message` of an `alert` level may use the placeholders
`{device}`, `{state}` and `{level}`; a placeholder that does anything more
than name one of them - `{state.__class__}`, `{device[0]}` - is refused and
logged, and no event is fired. Threshold wording comes from the integration's
translations, in the server's language.

An automation reacting to a low battery:

```yaml
automation:
  - alias: Battery low
    triggers:
      - trigger: event
        event_type: esp_weaver_alert
        event_data:
          kind: level
          active: true
    actions:
      - action: notify.mobile_app_phone
        data:
          title: "{{ trigger.event.data.title }}"
          message: "{{ trigger.event.data.message }}"
```

### Attribute block

With only a parameter name, the block can be written as one line: `state: "Power"`.

| Field | Required | Meaning |
|-------|----------|---------|
| `param` | yes | Device parameter name, **exact match**. On ESP RainMaker Neo the name is the parameter's ID, which the SDK limits to 15 bytes without a `.` |
| `optional` | no | Default `false`. When `true`, the entity is built even if the device does not report the parameter |
| `properties` | no | `read`, `write`, and on ESP RainMaker Neo `indexed`, in any combination. If omitted, the access is taken from the device. If written, it must equal the flags the device reports; only the device's storage flags (`time_series`, `simple_ts`, `persist`) are not part of the comparison. A parameter whose ESP RainMaker Neo firmware sets `indexed` needs `indexed` written here, and one whose firmware does not must not have it |
| `data_type` | no | `bool`, `int`, `float`, `string`, `array`, `object`, and on ESP RainMaker Neo `int64`. If omitted, it is taken from the device; otherwise it must equal the device's: `int` and `int64` are two types |
| `bounds` | no | `{ min, max, step }`, `min` and `max` required, `step` optional. If omitted, it is taken from the device; otherwise the whole block must equal the device's. Used by a `number` (slider range), a `light` colour temperature, a `climate` or `water_heater` target temperature, and by `scale`; a read-only reading does not use it |
| `scale` | no | `{ to: [low, high] }`, a linear mapping from device to Home Assistant values. Exactly two numbers |
| `map` | no | Device value to Home Assistant value table |
| `options` | no | Allowed values, as strings. If omitted, they are taken from the device's `valid_strs`; otherwise they must contain the same values, in any order. A device reporting an empty value reads as unknown. Any other value outside the list is logged as a warning and not shown: a `select` keeps its previous option, a `sensor` reads as unknown |
| `invert` | no | Negate on read and write |
| `state_when` | no | Rewrite a sensor reading by a companion parameter's value |
| `type` / `ui_type` | no | RainMaker type annotations. If omitted, it is taken from the device; otherwise it must equal the device's |

A field written in the profile that differs from what the device reports causes the
entity not to be created; the log names the entity, the field and both values.
