# Contributing to ESP-Weaver

Thank you for your interest in contributing to ESP-Weaver. This document provides guidelines for contributing to this project.

## Getting Started

### Prerequisites

- Python 3.14.2 or higher
- Home Assistant Core 2026.11.0 or higher
- An ESP device running ESP RainMaker or ESP RainMaker Neo firmware with local control (see the README, section "Device Firmware")

### Development Setup

1. Clone the repository:

   ```bash
   git clone https://github.com/espressif/esp_weaver.git
   cd esp_weaver
   ```

2. Create a virtual environment and install the test and lint dependencies. `requirements_test.txt` is the single list; it installs Home Assistant through `pytest-homeassistant`:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements_test.txt
   ```

   Nothing beyond `requirements_test.txt` is needed.

3. Run the tests to verify the setup:

   ```bash
   pytest tests/
   ```

4. To try the integration in a Home Assistant instance, copy it into that instance's `custom_components` directory. `install.sh` does this on Linux and macOS:

   ```bash
   ./install.sh /path/to/homeassistant/config
   ```

   On any platform:

   ```bash
   python -c "import shutil; shutil.copytree('custom_components/esp_weaver', '/path/to/config/custom_components/esp_weaver', dirs_exist_ok=True)"
   ```

## Code Style

The checks below are what CI runs; the versions are pinned in `requirements_test.txt`. Run them all before pushing:

```bash
ruff format custom_components tests tools
ruff check custom_components tests tools
mypy custom_components/esp_weaver tests
pylint custom_components/esp_weaver
codespell
yamllint .gitlab-ci.yml .github custom_components/esp_weaver/quality_scale.yaml
python tools/check_profile_keys.py
```

Pylint runs over the integration only.

The test suite has to stay above 95% line coverage, and the config flow (`flows/`) at 100%:

```bash
pytest tests/ --cov=custom_components/esp_weaver --cov-fail-under=95
pytest tests/ -k config_flow --cov=custom_components/esp_weaver/flows --cov-fail-under=100
```

### Style Guidelines

- Follow the Home Assistant core conventions; `pyproject.toml` carries the same ruff, mypy and pylint configuration
- Type hints on every function; mypy runs with the strict settings of `pyproject.toml` over the package
- Docstrings on every public function and class, one sentence stating what it does
- Lines under 88 characters
- `async`/`await` for all I/O; blocking calls go through `hass.async_add_executor_job`. Ruff's `ASYNC` rules fail the build on a blocking call inside a coroutine
- Anything that talks to a device, and the profile logic that does not need Home Assistant, belongs in the `aioespweaver` library, not here; the integration hands the library its host through `HomeAssistantHost` in `helpers/host.py`

## Change Process

The repository is developed on GitLab and mirrored to GitHub. The default branch is `master`.

1. Create a branch from `master`, named `<type>/<short-description>`, where `<type>` is one of the Conventional Commits types below
2. Make your changes, with tests for anything new or fixed
3. Run the checks above
4. Commit with a [Conventional Commits](https://www.conventionalcommits.org/) message: `feat: ...`, `fix: ...`, `docs: ...`, `refactor: ...`, `test: ...`, `chore: ...`
5. Add an entry to `CHANGELOG.md` under the version being prepared, in its `Added`, `Changed` or `Fixed` list, written for the user: describe what changes for the user, not which function changed
6. Open a pull request against `master` on GitHub (maintainers: a merge request on GitLab); CI has to pass before review

A pull request opened on GitHub cannot be merged there: the mirror is one-way. A maintainer fetches it into a branch on GitLab and merges it as a merge
request; the next mirror run carries it to GitHub.

Product profiles are not in this repository. They are maintained in the profile
repository, [`espressif/esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles), whose README describes how to
submit one. Both Espressif's reference products (`vendors/espressif/`, under
`classic/` and `neo/`) and contributed vendor profiles reach the integration
through the `esp-weaver-profiles` PyPI package. The service layer
(`service_layer.yaml`) maps the services the RainMaker SDKs define whatever the
product is; no vendor writes one, and it ships inside the `aioespweaver`
library (`aioespweaver/profiles/data/`), released with the SDK support it
follows.

The profile logic that needs no Home Assistant - the schema, the content
hash, binding and transforms - and everything that talks to a device is the
`aioespweaver` library, which the profile repository's CI also uses to
validate profiles.

`manifest.json` pins both to one release each, and `requirements_test.txt`
pins the same (a test holds them together). A change that needs a new
library or new built-in profiles is therefore two steps: release the
package, then raise the pin here, in both files. To work on either alongside
the integration, install the checkout over the release:

```bash
pip install -e ../aioespweaver -e ../esp-weaver-profiles
```

CI also runs `tools/check_profile_keys.py` so no device type declares the
same entity key twice.


### Guidelines

- Keep each change to one feature or fix
- Update the README and `docs/device_profiles_in_detail.md` when behaviour they describe changes; `README_zh.md` and `docs/device_profiles_in_detail_zh.md` are kept in step with them
- A new string goes in `strings.json` and in both `translations/*.json`; a new step or error in the flow needs a test
- A new or changed entity key in a shipped profile changes the `unique_id` of existing entities; `tools/check_profile_keys.py` lists them

## Reporting Issues

Use GitHub Issues to report bugs or request features.

### Bug Reports

Include the following information:

- Home Assistant version
- ESP-Weaver integration version
- ESP device model and firmware version
- The product profile the device is bound to
- Steps to reproduce
- Expected and actual behavior
- Relevant logs (Settings → System → Logs), and the integration's diagnostics download if the device is set up

### Feature Requests

Describe:

- The problem to be solved
- The proposed solution
- Any alternatives considered

## Code of Conduct

Be respectful and constructive in all interactions.

## License

By contributing, you agree that your contributions will be licensed under the Apache License 2.0.
