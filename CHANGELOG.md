# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.0.4] - 2026-12-25

### Added

- Home Assistant Marketplace manifest metadata (`categories`, `connectivity`,
  and `loggers`).
- Integration brand images under `brand/` (`icon`, `logo`, `dark_logo`, and
  their `@2x` variants).

### Changed

- Home Assistant 2026.11.0 or newer (Python 3.14.2 or newer) is now required.
- Device communication and profile logic moved to the `aioespweaver` package,
  and built-in product profiles moved to `esp-weaver-profiles` (maintained in
  the profile repository under `vendors/espressif/`). Home Assistant installs
  both from PyPI on first load after upgrading; existing devices keep their
  entities.
- Devices unreachable during setup now retry automatically ("Retrying setup")
  and complete setup immediately upon reappearing on mDNS, including after an
  IP address change.
- Profile validation errors now use Home Assistant's standard validation
  wording (for example, `required key not provided at 'model'`).

### Fixed

- Race conditions when unloading and setting up entries concurrently.
- Entity state updating before the device confirms a write.
- Entities remaining available after an unexpected refresh failure.
- Dual-mode lights without a `color_mode` parameter forgetting the last applied
  color mode (`hs` vs `color_temp`).

### Removed

- Runtime online fetching of the `esp-weaver-profiles` GitHub repository
  (`index.json` mirror); built-in product profiles now come directly from the
  `esp-weaver-profiles` PyPI package, alongside local custom profiles under
  `<config>/esp_weaver/`.
- Unused RainMaker cloud control, Bluetooth provisioning, and pull-request
  profile source code. Local network discovery and control work as before.

## [0.0.3] - 2026-12-09

### Added

- Local control of ESP RainMaker Neo devices, with built-in Neo profiles and
  per-SDK vendor directories (`classic/` and `neo/`).
- Profile support for RainMaker Neo features (`indexed` properties, `int64`
  values, unit validation, and Network Reset).
- Automatic skip of the PoP step for Security1 devices without a PoP.
- User guide and product profile / firmware mapping guides.

### Changed

- Home Assistant 2026.11 compatibility (updated climate, water heater, and
  device lookup APIs).
- Built-in Espressif profiles moved under `device_profiles/espressif/classic/`;
  product IDs and content are unchanged.
- Entities stay briefly available while a session reconnects, and actions
  automatically reopen the session instead of being dropped.
- Unreachable devices and busy sessions (such as when held by the ESP
  RainMaker Apps) are logged as warnings instead of repeated errors.

### Fixed

- Reconnection reliability: immediate reconnect on mDNS announcement, retry
  backoff, and restored entity availability after recovery.
- Entity behavior and persistence: date/time/datetime updates, numeric/boolean
  `map` and `state_when` keys after restart, fan speed scaling, and non-ASCII
  text encoding.
- Setup and repair flows: non-blocking security probing, confirmation before
  applying profile update repairs, Markdown escaping, and English/Simplified
  Chinese naming consistency.
- PoP redaction in debug logs, and handling of invalid JSON parameters and
  out-of-range datetimes.

## [0.0.2] - 2026-10-15

### Added

- YAML device profiles for mapping RainMaker devices and parameters to Home
  Assistant entities.
- Built-in profiles for 35 device types and support for local, URL-imported,
  and online vendor profiles.
- Twenty-one entity platforms, including climate, cover, fan, lock, media
  player, vacuum, valve, and water heater.
- ESP RainMaker Security2 and standard Security1 local-control compatibility.
- Profile reload, update detection, diagnostics, and repair notifications.
- The `EspWeaverNumberSetValue` voice intent for number entities.

### Changed

- Device setup now requires selecting a product profile. Entries created with
  0.0.1 must be removed and added again.
- Entity unique IDs now use `<node id>_<profile key>`.
- Device names and metadata now follow the connected device and selected
  product.
- Sensor alerts are emitted as `esp_weaver_alert` events for automations.
- Entities become unavailable after the first failed poll.
- The integration is now classified as `local_polling`.
- Simplified Chinese translations were revised.

### Fixed

- Security detection and connection errors during device setup.
- Recovery when a device is temporarily unreachable or changes IP address.
- Entity state after a device rejects a write.
- Removal of stale entities after firmware changes.
- Firmware-version refresh and diagnostics download.
- Atmospheric-pressure unit conversion.
- Repeated connection and profile-mismatch log messages.

## [0.0.1] - 2025-12-31

### Added

- Initial release
- mDNS/Zeroconf automatic device discovery
- ESP Local Control Sec0/Sec1 security protocol support
- Config Flow with device selection and PoP authentication
- Light entity with brightness, HS color, color temperature, and effects
- Sensor entities (temperature, humidity, pressure, etc.)
- Binary sensor entities (door/window, motion, vibration, touch)
- Number entities for threshold configuration
- Battery energy monitoring with charging status
- IMU gesture recognition (toss, flip, shake, rotation)
- Interactive input events and values
- Low power sleep state tracking with wake reason
- HTTP long-polling for real-time state updates
- Automatic reconnection with exponential backoff
- Multi-language support (English, Simplified Chinese)
- Diagnostics support with sensitive data redaction

[0.0.4]: https://github.com/espressif/esp_weaver/compare/v0.0.3...v0.0.4
[0.0.3]: https://github.com/espressif/esp_weaver/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/espressif/esp_weaver/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/espressif/esp_weaver/releases/tag/v0.0.1

