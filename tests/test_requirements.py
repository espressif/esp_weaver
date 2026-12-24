# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Tests that what is tested is what the manifest asks to be installed."""

import json
from pathlib import Path

from custom_components.esp_weaver.const import DOMAIN

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST = REPO_ROOT / "custom_components" / DOMAIN / "manifest.json"
TEST_REQUIREMENTS = REPO_ROOT / "requirements_test.txt"


def _manifest_requirements() -> list[str]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["requirements"]


def test_the_manifest_pins_every_requirement() -> None:
    """A range would let two installs of one release run different code."""
    requirements = _manifest_requirements()

    assert requirements
    for requirement in requirements:
        name, _, version = requirement.partition("==")
        assert name and version, requirement


def test_the_tests_run_against_what_the_manifest_requires() -> None:
    """The test requirements name the manifest's requirements, pin for pin."""
    tested = {
        line.strip()
        for line in TEST_REQUIREMENTS.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }

    assert set(_manifest_requirements()) <= tested
