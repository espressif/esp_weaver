# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Set an entry up through Home Assistant itself, against a node that is faked.

Everything between the config entry and the local control client is the real
thing: the setup, the coordinator, the device API and the platforms. Only the
client that talks to the node, and mDNS, are stood in for.
"""

import asyncio
from collections.abc import Generator
from datetime import timedelta
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from aioespweaver.client.device_api import ESPWeaverApi
from aioespweaver.discovered_device import DiscoveredDevice
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.esp_weaver.const import (
    CONF_NODE_ID,
    CONF_SECURITY_VERSION,
    DOMAIN,
)
from custom_components.esp_weaver.coordinator import AVAILABILITY_GRACE_SECONDS
from custom_components.esp_weaver.data import DATA_KEY, domain_data
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_HOST,
    CONF_PORT,
    EVENT_STATE_CHANGED,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from .conftest import (
    TEST_DEVICE_NAME,
    TEST_HOST,
    TEST_NODE_ID,
    TEST_PORT,
    node_binding_options,
)

MOVED_HOST = "192.168.1.77"
MOVED_PORT = 8081

# What the node answers a read with: a light that is on and a sensor, named
# the way the shipped profiles for those two device types expect.
NODE_CONFIG: dict[str, Any] = {
    "node_id": TEST_NODE_ID,
    "info": {"name": TEST_DEVICE_NAME, "fw_version": "1.0.0", "model": "*"},
    "devices": [
        {
            "name": "Light",
            "type": "esp.device.lightbulb",
            "primary": "Power",
            "params": [
                {
                    "name": "Power",
                    "type": "esp.param.power",
                    "data_type": "bool",
                    "properties": ["read", "write"],
                    "ui_type": "esp.ui.toggle",
                },
                {
                    "name": "Brightness",
                    "type": "esp.param.brightness",
                    "data_type": "int",
                    "properties": ["read", "write"],
                    "ui_type": "esp.ui.slider",
                    "bounds": {"min": 0, "max": 100, "step": 1},
                },
            ],
        },
        {
            "name": "Temperature Sensor",
            "type": "esp.device.temperature-sensor",
            "primary": "Temperature",
            "params": [
                {
                    "name": "Temperature",
                    "type": "esp.param.temperature",
                    "data_type": "float",
                    "properties": ["read"],
                    "ui_type": "esp.ui.text",
                },
            ],
        },
    ],
}
NODE_PARAMS: dict[str, Any] = {
    "Light": {"Power": True, "Brightness": 80},
    "Temperature Sensor": {"Temperature": 25.5},
}
NODE_PROPERTIES: list[dict[str, Any]] = [
    {
        "name": "config",
        "type": 1,
        "flags": 0,
        "value": json.dumps(NODE_CONFIG).encode(),
    },
    {
        "name": "params",
        "type": 1,
        "flags": 0,
        "value": json.dumps(NODE_PARAMS).encode(),
    },
]


def _client(properties: list[dict[str, Any]] | None, *, answers: bool) -> MagicMock:
    """Return a local control client for a node that answers, or does not."""
    client = MagicMock()
    client.connect = AsyncMock(return_value=answers)
    client.is_connected = AsyncMock(return_value=answers)
    client.has_session = answers
    client.get_property_values = AsyncMock(return_value=properties)
    client.disconnect = AsyncMock()
    return client


def _live_client() -> MagicMock:
    """Return a client whose session can be taken from it, as a device's can.

    ``taken()`` is the device closing the connection because another client
    opened a session. The client reports the loss once, as the real one does:
    at once if it ``noticed``, otherwise when a write finds the session gone.
    """
    client = MagicMock()
    state = {"up": False, "reported": False}

    async def connect() -> bool:
        state["up"] = True
        return True

    async def disconnect() -> None:
        state["up"] = False

    def report_loss() -> None:
        if not state["reported"]:
            state["reported"] = True
            client.set_connection_error_callback.call_args.args[0](TEST_NODE_ID)

    def taken(*, noticed: bool = True) -> None:
        state["up"] = False
        if noticed:
            report_loss()

    def write(*_: Any) -> bool:
        if not state["up"]:
            report_loss()
        return state["up"]

    client.connect = AsyncMock(side_effect=connect)
    client.disconnect = AsyncMock(side_effect=disconnect)
    client.is_connected = AsyncMock(side_effect=lambda: state["up"])
    type(client).has_session = property(lambda self: state["up"])
    client.get_property_values = AsyncMock(
        side_effect=lambda: NODE_PROPERTIES if state["up"] else None
    )
    client.set_property_values = AsyncMock(side_effect=write)
    client.taken = taken
    return client


@pytest.fixture
def node() -> Generator[MagicMock]:
    """The node at the entry's address: a light and a sensor, answering."""
    with patch(
        "aioespweaver.managers.connection_manager.ESPLocalCtrlClient"
    ) as client_class:
        client_class.return_value = _client(NODE_PROPERTIES, answers=True)
        yield client_class


@pytest.fixture(autouse=True)
def browser() -> Generator[MagicMock]:
    """The mDNS browser the device API starts, and the instance it starts it on."""
    with (
        patch(
            "custom_components.esp_weaver.helpers.host.zeroconf.async_get_instance",
            new_callable=AsyncMock,
        ),
        patch("aioespweaver.client.device_api.ServiceBrowser") as service_browser,
    ):
        yield service_browser


@pytest.fixture(autouse=True)
def announced() -> Generator[AsyncMock]:
    """Where the node announces itself on mDNS. Nowhere, until a test says."""
    with patch(
        "aioespweaver.managers.availability_manager.AvailabilityManager.lookup_address",
        new_callable=AsyncMock,
        return_value=None,
    ) as lookup:
        yield lookup


@pytest.fixture
def entry(hass: HomeAssistant, node_product_in_store: None) -> MockConfigEntry:
    """An entry for the test node, bound to its product."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=TEST_NODE_ID,
        title=TEST_DEVICE_NAME,
        data={
            CONF_HOST: TEST_HOST,
            CONF_PORT: TEST_PORT,
            CONF_NODE_ID: TEST_NODE_ID,
            CONF_SECURITY_VERSION: 0,
        },
        options=node_binding_options(),
    )
    entry.add_to_hass(hass)
    return entry


async def _set_up(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set the entry up and let everything it started settle."""
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _announce(
    hass: HomeAssistant,
    ip: str = TEST_HOST,
    port: int = TEST_PORT,
    node_id: str = TEST_NODE_ID,
    times: int = 1,
) -> None:
    """Have a node announce itself on mDNS, and let what follows settle."""
    api = domain_data(hass).api
    assert api is not None
    listener = api._global_listener
    assert listener is not None
    for _ in range(times):
        await listener._async_process_service(
            DiscoveredDevice(ip=ip, node_id=node_id, port=port), "added"
        )
    await hass.async_block_till_done()


def _entities(hass: HomeAssistant, entry: MockConfigEntry) -> list[er.RegistryEntry]:
    """Return the entities the entry has registered."""
    return er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)


def _all_available(hass: HomeAssistant, entry: MockConfigEntry) -> bool:
    """Say whether every entity of the entry has a state other than unavailable."""
    states = [hass.states.get(e.entity_id) for e in _entities(hass, entry)]
    return bool(states) and all(
        state is not None and state.state != STATE_UNAVAILABLE for state in states
    )


class TestANodeThatAnswers:
    """The ordinary start: the node is where the entry says, and answers."""

    async def test_the_entry_loads_with_its_entities(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """Read, then built: every entity is there and has the node's values."""
        await _set_up(hass, entry)

        assert entry.state is ConfigEntryState.LOADED
        entities = _entities(hass, entry)
        assert {entity.domain for entity in entities} >= {"light", "sensor"}
        assert _all_available(hass, entry)
        light = next(e for e in entities if e.domain == "light")
        state = hass.states.get(light.entity_id)
        assert state is not None
        assert state.state == "on"
        sensor = next(e for e in entities if e.domain == "sensor")
        state = hass.states.get(sensor.entity_id)
        assert state is not None
        assert state.state == "25.5"

        node.assert_called_once()
        assert node.call_args.args[:2] == (TEST_NODE_ID, TEST_HOST)
        node.return_value.connect.assert_awaited_once()
        assert entry.runtime_data.is_available is True

    async def test_the_device_is_registered(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """One device, by the node id, without a dead HTTP configuration link."""
        await _set_up(hass, entry)

        device = dr.async_get(hass).async_get_device_by_identifier(
            (DOMAIN, TEST_NODE_ID), entry.entry_id
        )
        assert device is not None
        assert device.configuration_url is None
        assert device.sw_version == "1.0.0"

    async def test_unloading_closes_the_session_and_stops_the_browser(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        node: MagicMock,
        browser: MagicMock,
    ) -> None:
        """Nothing of the device layer outlives the last entry."""
        await _set_up(hass, entry)

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.NOT_LOADED
        node.return_value.disconnect.assert_awaited()
        browser.return_value.cancel.assert_called_once()

    async def test_it_sets_up_again_after_a_reload(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """A reload reads the node again and finds the same entities."""
        await _set_up(hass, entry)
        before = {entity.unique_id for entity in _entities(hass, entry)}

        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.LOADED
        assert {entity.unique_id for entity in _entities(hass, entry)} == before
        assert _all_available(hass, entry)


class TestANodeThatDoesNotAnswer:
    """A node that is off: the entry is retried, with nothing set up for it."""

    async def test_the_entry_is_left_for_a_retry(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        node: MagicMock,
        browser: MagicMock,
    ) -> None:
        """No entities, no device, no session. The browser listens on for it."""
        node.return_value = _client(None, answers=False)

        await _set_up(hass, entry)

        assert entry.state is ConfigEntryState.SETUP_RETRY
        assert entry.reason is not None
        assert TEST_HOST in entry.reason
        assert _entities(hass, entry) == []
        assert (
            dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id) == []
        )
        api = domain_data(hass).api
        assert api is not None
        assert api.get_device(TEST_NODE_ID) is None
        assert api.registry.get_client(TEST_NODE_ID) is None
        browser.assert_called_once()
        browser.return_value.cancel.assert_not_called()

    async def test_it_loads_once_the_node_is_back(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        node: MagicMock,
    ) -> None:
        """The retry is a setup like any other."""
        node.return_value = _client(None, answers=False)
        await _set_up(hass, entry)
        states = [entry.state]

        node.return_value = _client(NODE_PROPERTIES, answers=True)
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        states.append(entry.state)

        assert states == [ConfigEntryState.SETUP_RETRY, ConfigEntryState.LOADED]
        assert {entity.domain for entity in _entities(hass, entry)} >= {
            "light",
            "sensor",
        }

    async def test_a_node_that_says_nothing_of_itself_is_retried_too(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """A session without an object model is nothing to build entities from."""
        node.return_value = _client(
            [{"name": "params", "value": b'{"Light": {"power": true}}'}], answers=True
        )

        await _set_up(hass, entry)

        assert entry.state is ConfigEntryState.SETUP_RETRY
        assert _entities(hass, entry) == []
        node.return_value.disconnect.assert_awaited()


class TestANodeThatComesBack:
    """A node that was off is switched on while its entry waits for a retry."""

    async def test_its_announcement_sets_the_entry_up(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """At once: no time passes here, so no retry has come round."""
        node.return_value = _client(None, answers=False)
        await _set_up(hass, entry)
        states = [entry.state]

        node.return_value = _client(NODE_PROPERTIES, answers=True)
        await _announce(hass)
        states.append(entry.state)

        assert states == [ConfigEntryState.SETUP_RETRY, ConfigEntryState.LOADED]
        assert {entity.domain for entity in _entities(hass, entry)} >= {
            "light",
            "sensor",
        }
        assert _all_available(hass, entry)

    async def test_it_is_set_up_where_it_announced_itself(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """A node that was off for a while may well have a new address."""
        clients = {
            TEST_HOST: _client(None, answers=False),
            MOVED_HOST: _client(NODE_PROPERTIES, answers=True),
        }
        node.side_effect = lambda _node_id, ip, **_: clients[ip]
        await _set_up(hass, entry)
        clients[TEST_HOST].connect.reset_mock()

        await _announce(hass, MOVED_HOST, MOVED_PORT)

        assert entry.state is ConfigEntryState.LOADED
        assert entry.data[CONF_HOST] == MOVED_HOST
        assert entry.data[CONF_PORT] == MOVED_PORT
        # The old address was not tried first.
        clients[TEST_HOST].connect.assert_not_awaited()
        assert _all_available(hass, entry)

    async def test_a_burst_of_announcements_sets_it_up_once(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """One setup, one session."""
        node.return_value = _client(None, answers=False)
        await _set_up(hass, entry)

        back = _client(NODE_PROPERTIES, answers=True)
        node.return_value = back
        await _announce(hass, times=3)

        assert entry.state is ConfigEntryState.LOADED
        back.connect.assert_awaited_once()

    async def test_a_node_that_announces_but_does_not_answer_is_waited_for_again(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        node: MagicMock,
        browser: MagicMock,
    ) -> None:
        """Announced a moment before it serves: the next try is seconds away."""
        node.return_value = _client(None, answers=False)
        await _set_up(hass, entry)

        await _announce(hass)
        states = [entry.state]

        browser.assert_called_once()
        browser.return_value.cancel.assert_not_called()

        node.return_value = _client(NODE_PROPERTIES, answers=True)
        await _announce(hass)
        states.append(entry.state)

        assert states == [ConfigEntryState.SETUP_RETRY, ConfigEntryState.LOADED]

    async def test_an_announcement_from_another_node_changes_nothing(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """Only the node the entry is for sets it up."""
        node.return_value = _client(None, answers=False)
        await _set_up(hass, entry)
        attempts = node.return_value.connect.await_count

        await _announce(hass, MOVED_HOST, MOVED_PORT, node_id="somebody-else")

        assert entry.state is ConfigEntryState.SETUP_RETRY
        assert node.return_value.connect.await_count == attempts
        assert entry.data[CONF_HOST] == TEST_HOST


class TestAWaitingEntryThatIsGivenUp:
    """Nothing listens on for an entry that is no longer waiting."""

    async def test_disabling_it_stops_the_browser(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        node: MagicMock,
        browser: MagicMock,
    ) -> None:
        """Nothing of the integration is called for it; the state is watched."""
        node.return_value = _client(None, answers=False)
        await _set_up(hass, entry)

        await hass.config_entries.async_set_disabled_by(
            entry.entry_id, ConfigEntryDisabler.USER
        )
        await hass.async_block_till_done()

        browser.return_value.cancel.assert_called_once()
        assert DOMAIN not in hass.data

    async def test_removing_it_stops_the_browser(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        node: MagicMock,
        browser: MagicMock,
    ) -> None:
        """An entry that never loaded is not unloaded before it goes."""
        node.return_value = _client(None, answers=False)
        await _set_up(hass, entry)

        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()

        browser.return_value.cancel.assert_called_once()
        assert DOMAIN not in hass.data

    async def test_reloading_it_keeps_the_browser(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        node: MagicMock,
        browser: MagicMock,
    ) -> None:
        """It goes through not-loaded on the way, but it is not disabled."""
        node.return_value = _client(None, answers=False)
        await _set_up(hass, entry)

        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.SETUP_RETRY
        browser.assert_called_once()
        browser.return_value.cancel.assert_not_called()


class TestAWaitingEntryBesideALoadedOne:
    """Two devices, one of them off: they share the browser."""

    @pytest.fixture
    def waiting(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> MockConfigEntry:
        """A second entry, for a node that is off; the first one's answers."""
        clients = {
            TEST_HOST: _client(NODE_PROPERTIES, answers=True),
            MOVED_HOST: _client(None, answers=False),
        }
        node.side_effect = lambda _node_id, ip, **_: clients[ip]
        waiting = MockConfigEntry(
            domain=DOMAIN,
            unique_id="node-that-is-off",
            title="Off",
            data={
                CONF_HOST: MOVED_HOST,
                CONF_PORT: MOVED_PORT,
                CONF_NODE_ID: "node-that-is-off",
                CONF_SECURITY_VERSION: 0,
            },
            options=node_binding_options(),
        )
        waiting.add_to_hass(hass)
        return waiting

    async def test_unloading_the_loaded_one_keeps_the_browser(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        waiting: MockConfigEntry,
        browser: MagicMock,
    ) -> None:
        """The other entry's node is still listened for."""
        await _set_up(hass, entry)
        assert entry.state is ConfigEntryState.LOADED
        assert waiting.state is ConfigEntryState.SETUP_RETRY

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()

        browser.return_value.cancel.assert_not_called()

        # And let go of once that one is given up as well.
        await hass.config_entries.async_remove(waiting.entry_id)
        await hass.async_block_till_done()

        browser.return_value.cancel.assert_called_once()

    async def test_disabling_the_waiting_one_leaves_the_loaded_one_its_browser(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        waiting: MockConfigEntry,
        browser: MagicMock,
    ) -> None:
        """What is shared goes with the last entry that needs it, not before."""
        await _set_up(hass, entry)

        await hass.config_entries.async_set_disabled_by(
            waiting.entry_id, ConfigEntryDisabler.USER
        )
        await hass.async_block_till_done()

        browser.return_value.cancel.assert_not_called()
        assert entry.state is ConfigEntryState.LOADED
        assert _all_available(hass, entry)


class TestANodeThatMoved:
    """A node that came back at another address while Home Assistant was down."""

    async def test_it_is_found_where_it_announces_itself(
        self,
        hass: HomeAssistant,
        entry: MockConfigEntry,
        node: MagicMock,
        announced: AsyncMock,
    ) -> None:
        """Loaded on the first try, and the entry remembers the new address."""
        clients = {
            TEST_HOST: _client(None, answers=False),
            MOVED_HOST: _client(NODE_PROPERTIES, answers=True),
        }
        node.side_effect = lambda _node_id, ip, **_: clients[ip]
        announced.return_value = (MOVED_HOST, MOVED_PORT)

        await _set_up(hass, entry)

        assert entry.state is ConfigEntryState.LOADED
        assert entry.data[CONF_HOST] == MOVED_HOST
        assert entry.data[CONF_PORT] == MOVED_PORT
        assert {call.args[1] for call in node.call_args_list} == {TEST_HOST, MOVED_HOST}
        # Set up once: writing the address down did not start it over.
        clients[MOVED_HOST].connect.assert_awaited_once()
        device = dr.async_get(hass).async_get_device_by_identifier(
            (DOMAIN, TEST_NODE_ID), entry.entry_id
        )
        assert device is not None
        assert device.configuration_url is None
        assert _all_available(hass, entry)


def _light(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    """Return the entity id of the node's light."""
    return next(e.entity_id for e in _entities(hass, entry) if e.domain == "light")


class TestASessionTakenByAnotherClient:
    """The device keeps one session; the phone app opening its own closes ours."""

    async def test_a_command_given_before_the_session_is_back_is_carried_out(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """The write reopens the session itself, and no entity shows the gap.

        Shown as unavailable the moment the loss was noticed, the light had
        the command dropped, and left an "unavailable" row in its history.
        """
        first, second = _live_client(), _live_client()
        node.return_value = first
        await _set_up(hass, entry)
        light = _light(hass, entry)
        changes = async_capture_events(hass, EVENT_STATE_CHANGED)

        node.return_value = second
        first.taken()
        assert entry.runtime_data.is_available is True

        await hass.services.async_call(
            "light", "turn_off", {ATTR_ENTITY_ID: light}, blocking=True
        )
        await hass.async_block_till_done()

        second.set_property_values.assert_awaited_once()
        assert entry.runtime_data.is_available is True
        assert _all_available(hass, entry)
        assert [
            event.data["entity_id"]
            for event in changes
            if event.data["new_state"].state == STATE_UNAVAILABLE
        ] == []

    async def test_a_loss_first_met_by_a_command_is_not_shown_either(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """The device does not say its session went; the write is what finds out."""
        first, second = _live_client(), _live_client()
        node.return_value = first
        await _set_up(hass, entry)
        light = _light(hass, entry)
        changes = async_capture_events(hass, EVENT_STATE_CHANGED)

        node.return_value = second
        first.taken(noticed=False)

        await hass.services.async_call(
            "light", "turn_off", {ATTR_ENTITY_ID: light}, blocking=True
        )
        await hass.async_block_till_done()

        second.set_property_values.assert_awaited_once()
        assert _all_available(hass, entry)
        assert [
            event.data["entity_id"]
            for event in changes
            if event.data["new_state"].state == STATE_UNAVAILABLE
        ] == []

    async def test_a_command_the_node_cannot_be_reached_for_leaves_the_grace_running(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """The write tried to reopen the session and could not: the grace runs on.

        While another controller keeps taking the session such a write fails
        with the device in order. The light is shown as gone when the grace
        ends, if the node is still gone then.
        """
        first = _live_client()
        node.return_value = first
        await _set_up(hass, entry)
        light = _light(hass, entry)
        coordinator = entry.runtime_data

        node.return_value = _client(None, answers=False)
        with patch.object(coordinator._connection, "start"):
            first.taken()
            changes = async_capture_events(hass, EVENT_STATE_CHANGED)
            with pytest.raises(HomeAssistantError):
                await hass.services.async_call(
                    "light", "turn_off", {ATTR_ENTITY_ID: light}, blocking=True
                )
            await hass.async_block_till_done()

            assert changes == []
            state = hass.states.get(light)
            assert state is not None
            assert state.state == STATE_ON

            async_fire_time_changed(
                hass,
                dt_util.utcnow() + timedelta(seconds=AVAILABILITY_GRACE_SECONDS + 1),
            )
            await hass.async_block_till_done()

        state = hass.states.get(light)
        assert state is not None
        assert state.state == STATE_UNAVAILABLE
        await hass.config_entries.async_unload(entry.entry_id)


class TestALoadedNodeSwitchedOffAndOn:
    """A node whose entry is loaded goes away, and comes back where it was."""

    async def test_its_announcement_brings_its_entities_back_at_once(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """Not at the next poll: the announcement is the node saying it is back.

        Skipped because the address had not changed, it left the entities
        unavailable for up to a minute after the node was answering again.
        """
        first, second = _live_client(), _live_client()
        node.return_value = first
        await _set_up(hass, entry)
        coordinator = entry.runtime_data

        # Gone for good, as far as the reconnection can tell: it is left out
        # here, so that what brings the node back is the announcement alone.
        with patch.object(coordinator._connection, "start"):
            first.taken()
            async_fire_time_changed(
                hass,
                dt_util.utcnow() + timedelta(seconds=AVAILABILITY_GRACE_SECONDS + 1),
            )
            await hass.async_block_till_done()
        assert not _all_available(hass, entry)

        node.return_value = second
        await _announce(hass)

        second.connect.assert_awaited_once()
        assert coordinator.is_available is True
        assert _all_available(hass, entry)
        await hass.config_entries.async_unload(entry.entry_id)


class TestSharedApiLifecycleConcurrency:
    """Shared API ownership across concurrent unloads and setup during cleanup."""

    async def test_concurrent_unload_keeps_shared_api_until_last_teardown(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """Concurrent unloads keep the shared API alive until the last finishes."""
        second_node_id = "node456"
        second_entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id=second_node_id,
            title="Floor lamp",
            data={**entry.data, CONF_NODE_ID: second_node_id},
            options=dict(entry.options),
        )
        await _set_up(hass, entry)
        second_entry.add_to_hass(hass)
        await _set_up(hass, second_entry)

        api = hass.data[DATA_KEY].api
        assert api is not None

        second_entered = asyncio.Event()
        allow_second_finish = asyncio.Event()
        original_unregister = ESPWeaverApi.unregister_device

        async def gated_unregister(self: ESPWeaverApi, node_id: str) -> None:
            if node_id == second_node_id:
                second_entered.set()
                await allow_second_finish.wait()
            await original_unregister(self, node_id)

        with (
            patch.object(ESPWeaverApi, "unregister_device", gated_unregister),
            patch.object(api, "cleanup", wraps=api.cleanup) as cleanup_spy,
        ):
            second_unload = asyncio.create_task(
                hass.config_entries.async_unload(second_entry.entry_id)
            )
            await second_entered.wait()

            first_result = await hass.config_entries.async_unload(entry.entry_id)
            assert first_result is True
            cleanup_spy.assert_not_awaited()
            assert DATA_KEY in hass.data

            allow_second_finish.set()
            second_result = await second_unload
            assert second_result is True
            cleanup_spy.assert_awaited_once()
            assert DATA_KEY not in hass.data

    async def test_setup_during_api_cleanup_uses_fresh_domain_data(
        self, hass: HomeAssistant, entry: MockConfigEntry, node: MagicMock
    ) -> None:
        """Domain data is dropped before awaiting API cleanup."""
        second_node_id = "node456"
        second_entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id=second_node_id,
            title="Floor lamp",
            data={**entry.data, CONF_NODE_ID: second_node_id},
            options=dict(entry.options),
        )
        await _set_up(hass, entry)
        closing_api = hass.data[DATA_KEY].api
        assert closing_api is not None

        cleanup_started = asyncio.Event()
        allow_cleanup_finish = asyncio.Event()
        original_cleanup = closing_api.cleanup

        async def gated_cleanup() -> None:
            cleanup_started.set()
            await allow_cleanup_finish.wait()
            await original_cleanup()

        with patch.object(closing_api, "cleanup", side_effect=gated_cleanup):
            unload_task = asyncio.create_task(
                hass.config_entries.async_unload(entry.entry_id)
            )
            await cleanup_started.wait()

            assert DATA_KEY not in hass.data

            second_entry.add_to_hass(hass)
            await hass.config_entries.async_setup(second_entry.entry_id)
            fresh_data = hass.data[DATA_KEY]
            assert fresh_data.api is not None
            assert fresh_data.api is not closing_api

            allow_cleanup_finish.set()
            assert await unload_task is True

        await hass.async_block_till_done()
        assert second_entry.state is ConfigEntryState.LOADED
        assert hass.data[DATA_KEY] is fresh_data
        assert fresh_data.api_owners == {second_entry.entry_id}
        await hass.config_entries.async_unload(second_entry.entry_id)
