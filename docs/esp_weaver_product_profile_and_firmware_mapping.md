# ESP-Weaver: Product Profile and Firmware Mapping

[中文](esp_weaver_product_profile_and_firmware_mapping_zh.md)

When [ESP-Weaver](https://github.com/espressif/esp_weaver) brings an ESP RainMaker device into Home Assistant, it does not read the firmware source and does not infer purpose from parameter types. Which entities a device becomes in Home Assistant, and which firmware parameter each entity attribute uses, is defined entirely by one YAML file: the **product profile**. What the firmware writes is what the profile must write; where the two disagree, the entity does not appear.

This article is for firmware engineers at solution providers and brands. Its goal is a clear model: how the firmware, the node configuration the device reports, and the profile relate to each other, and which profile fields are checked against the firmware and which are not. It walks through the esp-rainmaker [`led_light`](https://github.com/espressif/esp-rainmaker/tree/master/examples/led_light) example and Espressif's built-in Lightbulb profile end to end. The Evaluation Hub provides prebuilt firmware for this example, so the correspondence can be seen in your own Home Assistant without changing a line of code. The text uses ESP RainMaker firmware as its example; what differs for ESP RainMaker Neo firmware is in the section [ESP RainMaker Neo firmware](#esp-rainmaker-neo-firmware). This is not a field manual; the reference documents already cover every field's values, whether it is required, and what happens when it is wrong:

- [Developing a product profile: from firmware to Home Assistant](developing_a_product_profile.md): read when writing your first profile. It has the firmware-side checklist, a complete example, the writing steps, the first verification, and common problems.
- [Device profiles in detail](device_profiles_in_detail.md): read when you need to know how a field is written, how an edit takes effect, or why an entity is missing, especially its [field reference](device_profiles_in_detail.md#field-reference).
- [Product profile file format](https://github.com/espressif/esp-weaver-profiles/blob/main/docs/profile_format.md): read before submitting to the public repository. It has the top-level field rules, the rules for IDs and display names, the index, and CI validation.

The steps for adding a device in Home Assistant are in [ESP-Weaver User Guide: Integrating RainMaker Devices with Home Assistant](esp_weaver_user_guide.md).

## Firmware, node configuration, and profile

After the firmware starts, RainMaker assembles the node's devices, parameters, and services into a JSON **node configuration** (called `config` below) and passes it unchanged to ESP-Weaver over the local control channel. What ESP-Weaver checks is this `config` against the profile, not the source code. That is the key to reading a profile: what the code writes explicitly, what the standard device and parameter functions add implicitly, and the defaults that apply when nothing is written all appear in `config`; the profile is the Home Assistant-side description of `config`. When firmware and profile disagree, `config` is the most direct place to look.

![Firmware code, node configuration, and product profile side by side: device type, parameter name, model](figures/esp-weaver-profile-firmware-mapping-en.png)

Only three places must agree across the three: device type, parameter name, and model. They decide, respectively, which entities are created, which parameter each attribute connects to, and whether the device belongs to this product:

| Firmware code | Where it appears in `config` | Profile field | Consistency rule |
|---|---|---|---|
| `esp_rmaker_device_create(name, type, …)` or a standard device function such as `esp_rmaker_lightbulb_device_create(…)` | `devices[].type` (e.g. `esp.device.lightbulb`) | `devices[].type` | Identical string |
| The **`name`** of `esp_rmaker_param_create(name, type, …)` or of a standard parameter function such as `esp_rmaker_brightness_param_create(name, …)` | `devices[].params[].name` (e.g. `Brightness`) | `entities[].attributes.<attribute>.param` | Exact match on `name`; never inferred from `type` |
| `esp_rmaker_node_add_model(node, model)` | `info.model`; firmware with the `model` TXT record also advertises it over mDNS | `model` | Byte-for-byte identical; compared only for devices that advertise a model over mDNS |

Two points are commonly misunderstood. RainMaker standardizes a parameter's `type` (`esp.param.brightness`), but ESP-Weaver matches on its `name` (`Brightness`); if the firmware renames `Brightness` to `Level`, the profile must be changed accordingly. Also, when `esp_rmaker_node_add_model` is not called, `model` is the firmware project name; the `"*"` in Espressif's built-in profiles is a plain string, not a wildcard, and stands only for devices whose model is exactly `*`. The firmware also needs RainMaker local control enabled (`CONFIG_ESP_RMAKER_LOCAL_CTRL_AUTO_ENABLE`) for ESP-Weaver to discover the device on the local network; local control configuration and security levels are covered in the [ESP RainMaker local control usage guide](https://docs.rainmaker.espressif.com/docs/dev/firmware/fw_usage_guides/local-control-usage).

## Walking through led_light

**Firmware side.** In the `led_light` example's `app_main.c`, only the following lines matter to the profile:

`examples/led_light/main/app_main.c` (excerpt):

```c
esp_rmaker_node_t *node = esp_rmaker_node_init(&rainmaker_cfg, "ESP RainMaker Device", "Lightbulb");

light_device = esp_rmaker_lightbulb_device_create("Light", NULL, DEFAULT_POWER);
esp_rmaker_device_add_param(light_device, esp_rmaker_brightness_param_create(ESP_RMAKER_DEF_BRIGHTNESS_NAME, DEFAULT_BRIGHTNESS));
esp_rmaker_device_add_param(light_device, esp_rmaker_hue_param_create(ESP_RMAKER_DEF_HUE_NAME, DEFAULT_HUE));
esp_rmaker_device_add_param(light_device, esp_rmaker_saturation_param_create(ESP_RMAKER_DEF_SATURATION_NAME, DEFAULT_SATURATION));
esp_rmaker_node_add_device(node, light_device);
```

`esp_rmaker_lightbulb_device_create()` creates a device of type `esp.device.lightbulb` and automatically adds the `Name` and `Power` parameters; `esp_rmaker_brightness_param_create()` and the other standard parameter functions already set the read/write flags, the UI type, and the value range; the `ESP_RMAKER_DEF_BRIGHTNESS_NAME` family of macros has the values `Brightness`, `Hue`, and `Saturation`. The code does not call `esp_rmaker_node_add_model`.

**Node configuration.** The part of the `config` this device reports that matters to the profile is:

```json
{
  "info": { "name": "ESP RainMaker Device", "fw_version": "1.0", "type": "Lightbulb", "model": "led_light" },
  "devices": [{
    "name": "Light",
    "type": "esp.device.lightbulb",
    "primary": "Power",
    "params": [
      { "name": "Name",       "type": "esp.param.name",       "data_type": "string", "properties": ["read", "write"] },
      { "name": "Power",      "type": "esp.param.power",      "data_type": "bool",   "properties": ["read", "write"], "ui_type": "esp.ui.toggle" },
      { "name": "Brightness", "type": "esp.param.brightness", "data_type": "int",    "properties": ["read", "write"], "bounds": { "min": 0, "max": 100, "step": 1 }, "ui_type": "esp.ui.slider" },
      { "name": "Hue",        "type": "esp.param.hue",        "data_type": "int",    "properties": ["read", "write"], "bounds": { "min": 0, "max": 360, "step": 1 }, "ui_type": "esp.ui.hue-slider" },
      { "name": "Saturation", "type": "esp.param.saturation", "data_type": "int",    "properties": ["read", "write"], "bounds": { "min": 0, "max": 100, "step": 1 }, "ui_type": "esp.ui.slider" }
    ]
  }]
}
```

`Name`, `Power`, the `ui_type` and `bounds` values, and the default model `led_light`, none of which appear in the code, are all here. `config` also has a `services` section listing the standard services such as time, system, and local control; it is unrelated to the product profile and is omitted here.

**Profile side.** An excerpt of Espressif's built-in Lightbulb profile follows; the comments mark each field's relationship to the firmware (the three groups are explained in the next section). `Power` is required, while brightness, hue, saturation, color temperature, and light mode are all `optional: true`, so single-color, dimmable, and color bulbs share this one profile; `led_light` has no color temperature or light mode, so those attributes are skipped without affecting the entity:

`vendors/espressif/classic/lightbulb.yaml` in the profile repository (excerpt):

```yaml
version: 1                          # HA side: format version
vendor: espressif                   # HA side: vendor ID
vendor_label: "Espressif"           # HA side: vendor display name
product: lightbulb                  # HA side: product ID
product_label: "Lightbulb"          # HA side: product display name
model: "*"                          # match: the device's model

devices:
  - type: esp.device.lightbulb      # match: devices[].type in config
    entities:
      - platform: light             # HA side: Home Assistant platform
        name: "Lightbulb"           # HA side: entity name
        key: lightbulb              # HA side: the entity's stable identifier
        attributes:
          state:
            param: "Power"                  # match: params[].name in config
            type: esp.param.power           # check: takes effect only if equal to config
            data_type: bool                 # check
            ui_type: esp.ui.toggle          # check
            properties: [read, write]       # check
          brightness:
            param: "Brightness"             # match
            type: esp.param.brightness      # check
            data_type: int                  # check
            ui_type: esp.ui.slider          # check
            properties: [read, write]       # check
            optional: true                  # HA side: entity is still created if the device lacks it
            bounds: { min: 0, max: 100, step: 1 }   # check
            scale: { to: [0, 255] }         # HA side: converts to Home Assistant's brightness range
          # hue, saturation, color_temp_kelvin, color_mode: same structure as brightness, all optional
```

**Model.** Comparing the two excerpts above shows one difference: the model in `config` is `led_light`, and in the profile it is `*`. The device can still use this profile, because the model is compared only for devices that advertise a model over mDNS:

- With firmware without the `model` TXT record (the prebuilt firmware from the Evaluation Hub is such firmware), the device advertises no model. It is listed in the add wizard as **Other device**, and the model is not compared when it is added; the value of `info.model` has no effect.
- With firmware with the `model` TXT record, a device that sets no model advertises the project name `led_light`, which is not `*`, so it is not listed under the built-in products. In that case add the line `esp_rmaker_node_add_model(node, "*");` after `esp_rmaker_node_init()`; the device is then listed as `Lightbulb-*-1`, and the model is compared once more with `info.model` after connecting.

**Result.** After adding, one `light` entity appears in Home Assistant: on/off maps to `Power`, brightness to `Brightness` (0–100 converted to 0–255), hue and saturation to `Hue` and `Saturation`. The device also has a few button entities and time zone entities; they come from the integration's built-in **service layer** (`service_layer.yaml`), which covers RainMaker's standard services such as `esp.service.system` and `esp.service.time` for every product. A product profile does not need to, and should not, declare them again.

## The three groups of profile fields

By their relationship to the firmware, profile fields fall into three groups, which are the tags in the comments above:

| Group | Fields | Relationship to the firmware | What to do |
|---|---|---|---|
| **Match** | `model`, `devices[].type`, `devices[].name` (with several instances), `attributes.*.param` | Must agree with the firmware; each field corresponds to one line of firmware code. If they do not match, the device or the entity does not appear | Fill in from the firmware |
| **Check** | `type` (parameter type), `data_type`, `ui_type`, `properties`, `bounds`, `options` | What the firmware sets is reported in `config` (`options` corresponds to `valid_strs` in `config`). If they are omitted from the profile, the firmware's values are used unchanged; **if they are written, they are an assertion about the firmware**: each is compared against `config` during resolution, and any difference means the entity is not created and the difference is logged. ESP RainMaker Neo firmware also reports a `unit` on a parameter; where a unit is reported for a sensor's reading, a number entity's value, or the temperatures of a climate or water heater entity, it is compared with the entity's `unit`, and the entity is likewise not created when the two are different units | Either leave them out or make them identical to the firmware; when writing your own profile, start with `param` only |
| **HA side** | `version`, `vendor`, `product`, the `label` fields, `platform`, `entities[].name`, `key`, `optional`, `scale`, `map`, plus entity-level fields such as `unit`, `device_class`, `icon`, `alert`, `threshold` | No counterpart in the firmware (except `unit` on ESP RainMaker Neo, see the row above); they only decide how the device is shown, converted, and handled in Home Assistant | Write as Home Assistant needs; do not change `key` once released |

A simple rule: any field not in the first two rows is HA side. Whether each field is required, its allowed values, the short form (`state: "Power"` is equivalent to `{ param: "Power" }`), and what happens when it is wrong are all in the [field reference of Device profiles in detail](device_profiles_in_detail.md#field-reference).

## When you need a profile of your own

A device that runs standard RainMaker firmware and has only one standard device type on its node does not need one: choose the Espressif built-in product when adding it, as with `led_light`. You need a profile for your own product in three cases: the firmware declares a non-standard device type; it adds parameters beyond the specification to a standard device, or renames a standard parameter; or one node has several device types (each built-in product describes only one). You also need your own profile if the product is to appear in the product list under your own brand and name. To start, follow these three steps:

1. **Settle the three places in the firmware.** Call `esp_rmaker_node_add_model(node, "F1")` to set an explicit model, and confirm each device's type and each parameter's `name`. Firmware without the `model` TXT record does not advertise the model over mDNS; such devices are listed in the add wizard as **Other device**, and the model is not compared. With firmware that has the record, the integration filters and compares by model, so set the model explicitly for products intended for mass production. The full list of items to confirm is the development guide's [firmware-side checklist](developing_a_product_profile.md#firmware-side-checklist).
2. **Copy from a built-in profile.** Find the file for the device type under [`vendors/espressif/classic/`](https://github.com/espressif/esp-weaver-profiles/tree/main/vendors/espressif/classic) in the profile repository (`vendors/espressif/neo/` for ESP RainMaker Neo firmware), copy the whole `- type:` block under `devices:` (one block per type on the node, each kept whole), change `vendor`, `product`, `model`, and the `label` fields, then adjust `param` to the firmware and add or remove entities as needed. Steps and caveats are in the development guide's [Writing a profile](developing_a_product_profile.md#writing-a-profile).
3. **Verify in Home Assistant.** Place the file in the `esp_weaver/` folder under the configuration directory, choose the product when adding the device, then turn on the integration's debug logging and check **Settings** → **System** → **Logs** for skipped entities and undeclared device types (an entity not created because the profile and the device's report disagree is logged as an error even without debug logging). When the profile and the device do not agree, download diagnostics from the device page: `profiles.reported` is the device types and parameter names the device actually reported, and `profiles.skipped` lists each skipped entity and the reason. The verification sequence and common problems are in the development guide's [Placement and first verification](developing_a_product_profile.md#placement-and-first-verification). After the verification succeeds, open a PR following the [Submitting](https://github.com/espressif/esp-weaver-profiles/blob/main/README.md#submitting) section of the [`esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles) README; once merged and released in `esp-weaver-profiles`, it ships built in when ESP-Weaver updates its package pin (and users can also place it in `<config>/esp_weaver/` in the meantime).

## ESP RainMaker Neo firmware

The correspondence above holds for [ESP RainMaker Neo](https://github.com/espressif/esp-rainmaker-neo-firmware) firmware as well: it is still the three places, device type, parameter name, and model. The differences are as follows.

- **The integration determines the SDK itself.** A Neo device advertises the mDNS service `_esp_rmaker_ctrl._tcp`; from this the integration knows it is a Neo device and reads `config` over Neo's local control protocol. There is no SDK to select in the add wizard.
- **The parameter name to match is the `id`.** Neo's `config` identifies devices and parameters by `id` instead of `name`, and the integration uses the `id` as the `name` once it has read it. So in a profile, `param` is the parameter's `id`, and `devices[].name` is the device's `id`.
- **Check fields follow what Neo reports.** The two SDKs report some parameters differently. Take the light mode parameter `Light Mode`: the standard parameter of ESP RainMaker Neo reports the value range 1–2; ESP RainMaker has no standard parameter function for it, and the built-in classic file declares 0–2 (0 meaning unknown). Where Neo firmware sets the `indexed` flag on a parameter, the profile's `properties` must list `indexed` too. The Espressif built-in products therefore come as two sets of files, `espressif/classic/` for ESP RainMaker devices and `espressif/neo/` for ESP RainMaker Neo devices; a product takes one row in the product list, and which file is bound follows from the selected device.
- **Your own product can have one file or one per SDK.** A file placed directly in the `esp_weaver/` folder is for devices of both SDKs. Where the two kinds of firmware report differently, write one file for each and put them under `esp_weaver/<vendor>/classic/` and `esp_weaver/<vendor>/neo/`, with the same `vendor`, `product`, and display names in both. The public repository is stricter: every file goes under `vendors/<vendor>/classic/` or `vendors/<vendor>/neo/`, so a product for both SDKs has a file in each, even where the two are the same.

## Summary

ESP-Weaver checks the `config` a device reports at runtime, not the source code. The firmware decides three things, device type, parameter name, and model, and the profile writes three fields to match: `devices[].type`, `attributes.*.param`, and `model`. Check fields take the firmware's values when left out and must agree when written; everything else concerns only the Home Assistant side. Standard firmware uses the built-in profiles unchanged; for a custom device type or parameter, copy a built-in file, change the three places, and verify from the `esp_weaver/` folder. ESP RainMaker Neo firmware follows the same rules, with its own set of built-in files.

Further reading:

- [Developing a product profile: from firmware to Home Assistant](developing_a_product_profile.md): the complete guide to writing a first profile
- [Device profiles in detail](device_profiles_in_detail.md): field reference, how edits take effect, troubleshooting
- [Product profile file format](https://github.com/espressif/esp-weaver-profiles/blob/main/docs/profile_format.md) and the [`esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles) README: format rules, directory layout, index and CI validation
- Standard device and parameter types (ESP RainMaker): [`esp_rmaker_standard_types.h`](https://github.com/espressif/esp-rainmaker/blob/master/components/esp_rainmaker/include/esp_rmaker_standard_types.h), [`esp_rmaker_standard_params.h`](https://github.com/espressif/esp-rainmaker/blob/master/components/esp_rainmaker/include/esp_rmaker_standard_params.h)
- Standard device and parameter types (ESP RainMaker Neo): [`esp_rmaker_standard_types.h`](https://github.com/espressif/esp-rainmaker-neo-firmware/blob/main/components/esp_rmaker_neo/include/esp_rmaker_standard_types.h), [`esp_rmaker_standard_params.h`](https://github.com/espressif/esp-rainmaker-neo-firmware/blob/main/components/esp_rmaker_neo/include/esp_rmaker_standard_params.h)

Submit questions and feedback to the [ESP-Weaver issue tracker](https://github.com/espressif/esp_weaver/issues).
