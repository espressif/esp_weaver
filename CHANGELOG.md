# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.0.3] - 2026-12-09

### Added

- Local control of ESP RainMaker Neo devices, found through the
  `_esp_rmaker_ctrl._tcp` mDNS service and set up like classic RainMaker
  devices.
- Built-in profiles for RainMaker Neo beside the classic ones; a device is
  bound to the profile for its SDK automatically.
- Vendor profiles can be filed per SDK under `classic/` and `neo/`.
- The `indexed` property and the `int64` data type in profiles, and a Network
  Reset button, for RainMaker Neo devices.
- The unit a RainMaker Neo device reports for a parameter is checked against
  the unit its entity shows; where they differ the entity is not created and
  the difference is logged.
- Devices running Security1 without a PoP are added without the PoP step.
- An icon for the `esp_weaver.reload` action.

### Changed

- Home Assistant 2026.11 compatibility: climate and water heater temperatures
  and the device lookup no longer use deprecated APIs.
- Built-in Espressif profiles moved to `device_profiles/espressif/classic/`;
  product IDs and content are unchanged.
- The PoP step points to the ESP RainMaker Apps, which show the PoP on the
  node details page.
- Entities stay available for 5 seconds after a connection is lost, so a
  session that only has to be reopened no longer shows as unavailable. An
  action taken meanwhile reopens the session and is still sent.
- A device that cannot be reached at its address is no longer logged as two
  errors on every attempt; the warning that the connection failed remains.

### Fixed

- A device that came back online staying unavailable for up to a minute; it
  is reconnected as soon as it announces itself over mDNS.
- Reconnection giving up after a single attempt; it now retries with growing
  delays and again with every poll.
- Actions being dropped without an error while the session was being
  reopened, for example after one of the ESP RainMaker Apps had taken it over.
- Entities staying unavailable after the connection had already been
  restored.
- Vendor and product lists showing internal IDs instead of names after a
  choice, and names containing `*` being garbled.
- Profile update repair applying the change before it was confirmed.
- Non-ASCII text written to a device arriving as `\uXXXX` escapes.
- The PoP of a device being written to the log while debug logging was
  enabled.
- Handling of invalid JSON parameters and out-of-range datetimes reported by
  devices.
- Inconsistent entity and product names in English and Simplified Chinese.
- Date, time and datetime entities keeping the first value they showed after
  the device reported, or was sent, another one.
- A `map` or `state_when` keyed by numbers or booleans no longer matching
  what the device reports once Home Assistant had restarted, which left a
  light without its color mode and a select, lock or fan direction unknown.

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

[0.0.3]: https://github.com/espressif/esp_weaver/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/espressif/esp_weaver/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/espressif/esp_weaver/releases/tag/v0.0.1

