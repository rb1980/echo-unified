"""Real HA registry and lifecycle tests; no external HA or devices are contacted."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aioesphomeapi import NumberInfo, build_device_unique_id
from homeassistant import config_entries
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.echo_unified import async_setup_entry, async_unload_entry
from custom_components.echo_unified.ha_discovery import snapshot
from custom_components.echo_unified.websocket import ws_subscribe


async def test_real_registry_native_id_join_and_redaction(hass):
    entry = MockConfigEntry(domain="esphome", data={})
    entry.add_to_hass(hass)
    native = NumberInfo(object_id="speaker_gain", key=123, name="Speaker gain")
    entry.runtime_data = SimpleNamespace(
        device_info=SimpleNamespace(mac_address="00:00:00:00:00:01"),
        info={"number": {123: native}},
    )
    devices, entities = dr.async_get(hass), er.async_get(hass)
    root = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("esphome", "fixture-root")},
        manufacturer="TECHO5",
        name="Fixture Dot",
    )
    child = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("esphome", "fixture-playback")},
        via_device_id=root.id,
    )
    registered = entities.async_get_or_create(
        "number",
        "esphome",
        build_device_unique_id(entry.runtime_data.device_info.mac_address, native),
        config_entry=entry,
        device_id=child.id,
        original_name="Speaker gain",
    )
    registered = entities.async_update_entity(
        registered.entity_id, new_entity_id="number.user_renamed"
    )
    hass.states.async_set(
        registered.entity_id,
        "4",
        {
            "min": 0,
            "max": 6,
            "step": 1,
            "unit_of_measurement": "dB",
            "secret": "DO_NOT_RETURN",
        },
    )
    data = snapshot(hass)
    assert data["devices"][0]["id"] == root.id
    assert data["devices"][0]["controls"]["gain"]["entity_id"] == "number.user_renamed"
    assert data["devices"][0]["controls"]["gain"]["value"] == 4
    assert "DO_NOT_RETURN" not in str(data)
    assert "00:00:00:00:00:01" not in str(data)
    assert "state" not in data["devices"][0]["entities"][0]


async def test_config_flow_single_instance(hass):
    # Dependencies are HA-owned; isolate our config flow from hardware integrations.
    from unittest.mock import patch

    with patch(
        "homeassistant.config_entries.async_process_deps_reqs", new_callable=AsyncMock
    ):
        await check_config_flow(hass)


async def check_config_flow(hass):
    result = await hass.config_entries.flow.async_init(
        "echo_unified", context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == "form"
    with patch("custom_components.echo_unified.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    again = await hass.config_entries.flow.async_init(
        "echo_unified", context={"source": config_entries.SOURCE_USER}
    )
    assert again["type"] == "abort" and again["reason"] == "already_configured"


async def test_setup_reload_does_not_register_static_paths_or_commands_twice(hass):
    hass.http = SimpleNamespace(async_register_static_paths=AsyncMock())
    entry = MockConfigEntry(domain="echo_unified")
    with (
        patch(
            "custom_components.echo_unified.websocket_api.async_register_command"
        ) as register,
        patch(
            "custom_components.echo_unified.panel_custom.async_register_panel",
            new_callable=AsyncMock,
        ) as panel,
        patch("custom_components.echo_unified.ha_frontend.async_remove_panel"),
    ):
        assert await async_setup_entry(hass, entry)
        assert panel.call_args.kwargs["require_admin"] is True
        assert await async_unload_entry(hass, entry)
        assert await async_setup_entry(hass, entry)
        assert register.call_count == 7
        assert hass.http.async_register_static_paths.call_count == 1
        await async_unload_entry(hass, entry)


async def test_subscription_updates_and_unload_cleanup(hass):
    hass.data["echo_unified"] = {"active": True, "subscriptions": set()}
    connection = MagicMock()
    connection.subscriptions = {}
    message = {"id": 1, "type": "echo_unified/subscribe"}
    with (
        patch(
            "custom_components.echo_unified.websocket.snapshot",
            return_value={"devices": []},
        ) as read,
        patch("custom_components.echo_unified.websocket.async_call_later") as later,
    ):
        ws_subscribe(hass, connection, message)
        assert read.call_count == 1
        hass.bus.async_fire("device_registry_updated", {"action": "create"})
        await hass.async_block_till_done()
        assert later.call_count == 1
        connection.subscriptions[1]()
        later.return_value.assert_called_once()
        assert not hass.data["echo_unified"]["subscriptions"]
        hass.bus.async_fire("device_registry_updated", {})
        await hass.async_block_till_done()
        assert later.call_count == 1


async def test_non_admin_cannot_subscribe(hass):
    connection = MagicMock()
    connection.user = SimpleNamespace(is_admin=False)
    with patch("custom_components.echo_unified.websocket.snapshot") as read:
        with pytest.raises(
            __import__(
                "homeassistant.exceptions", fromlist=["Unauthorized"]
            ).Unauthorized
        ):
            ws_subscribe(hass, connection, {"id": 1})
        read.assert_not_called()


async def test_authenticated_websocket_subscription(hass, hass_ws_client):
    from homeassistant.components import websocket_api

    hass.data["echo_unified"] = {"active": True, "subscriptions": set()}
    websocket_api.async_register_command(hass, ws_subscribe)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "echo_unified/subscribe"})
    assert (await client.receive_json())["success"] is True
    event = await client.receive_json()
    assert event["event"]["access"] == "read_only"
    assert event["event"]["devices"] == []
    await client.send_json({"id": 2, "type": "unsubscribe_events", "subscription": 1})
    assert (await client.receive_json())["success"] is True
    assert not hass.data["echo_unified"]["subscriptions"]


async def test_real_non_admin_websocket_rejected(
    hass, hass_ws_client, hass_read_only_user
):
    from homeassistant.components import websocket_api

    hass.data["echo_unified"] = {"active": True, "subscriptions": set()}
    websocket_api.async_register_command(hass, ws_subscribe)
    refresh = await hass.auth.async_create_refresh_token(
        hass_read_only_user, "http://fixture.local"
    )
    client = await hass_ws_client(
        hass, access_token=hass.auth.async_create_access_token(refresh)
    )
    await client.send_json({"id": 1, "type": "echo_unified/subscribe"})
    result = await client.receive_json()
    assert result["success"] is False
    assert not hass.data["echo_unified"]["subscriptions"]


async def test_actual_panel_registration_and_static_assets(hass, hass_client):
    from homeassistant.components import frontend
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain="echo_unified")
    assert await async_setup_entry(hass, entry)
    panel = hass.data[frontend.DATA_PANELS]["echo-unified"]
    assert panel.require_admin is True
    client = await hass_client()
    response = await client.get("/echo-unified-frontend/panel.js")
    assert response.status == 200
    assert "echo_unified/subscribe" in await response.text()
    assert await async_unload_entry(hass, entry)
    assert "echo-unified" not in hass.data[frontend.DATA_PANELS]


async def test_native_admin_metadata_uses_public_runtime_connection_and_overrides(hass):
    entry = MockConfigEntry(domain="esphome", data={"password": "DO_NOT_RETURN"})
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        client=SimpleNamespace(connected_address="192.0.2.4"),
        device_info=SimpleNamespace(
            mac_address="00:00:00:00:00:01",
            project_name="LibreEcho.satellite",
            project_version="0.14.0",
            esphome_version="2026.9.0",
            webserver_port=8080,
        ),
        info={},
    )
    root = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("esphome", "fixture-admin")},
        name="Generic device",
        manufacturer="ESPHome",
    )
    admin_entry = MockConfigEntry(
        domain="echo_unified",
        options={"admin_urls": {root.id: "https://device.example/admin"}},
    )
    admin_entry.add_to_hass(hass)
    result = snapshot(hass)["devices"][0]
    assert result["runtime"] == "libreecho"
    assert result["native_admin"]["project_version"] == "0.14.0"
    assert result["native_admin"]["url_source"] == "user_configured"
    assert result["native_admin"]["url"] == "https://device.example/admin"
    assert "DO_NOT_RETURN" not in str(result)
    hass.config_entries.async_update_entry(admin_entry, options={})
    assert (
        snapshot(hass)["devices"][0]["native_admin"]["url"] == "http://192.0.2.4:8080/"
    )


async def test_snapshot_reads_only_visible_fleet_states(hass):
    entry = MockConfigEntry(domain="esphome")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    registry = er.async_get(hass)
    for name in ("visible", "hidden", "disabled", "foreign"):
        device = devices.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("esphome", name)},
            manufacturer="TECHO5" if name != "foreign" else "Other",
        )
        row = registry.async_get_or_create(
            "select",
            "esphome",
            name,
            suggested_object_id=name,
            config_entry=entry,
            device_id=device.id,
            hidden_by=er.RegistryEntryHider.USER if name == "hidden" else None,
            disabled_by=er.RegistryEntryDisabler.USER if name == "disabled" else None,
        )
        hass.states.async_set(
            row.entity_id, name, {"options": [name, "choice-" + name], "min": 1}
        )
    with patch.object(type(hass.states), "get", wraps=hass.states.get) as get:
        data = snapshot(hass)
        assert {c.args[0] for c in get.call_args_list} == {"select.visible"}
    assert len(data["devices"]) == 3
    for device in data["devices"]:
        entity = device["entities"][0]
        if entity["hidden"] or entity["disabled"]:
            assert entity["metadata"] == {}
            assert not {"value", "options"} & entity["ui"].keys()
            assert not entity["ui"]["writable"]
