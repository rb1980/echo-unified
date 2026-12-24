"""Per-user favorites: storage sanitation, isolation and websocket commands."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.components import websocket_api
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.echo_unified import favorites
from custom_components.echo_unified.const import DOMAIN
from custom_components.echo_unified.websocket import ws_set_favorites, ws_subscribe

DEVICE = {
    "id": "device-1",
    "entities": [
        {"entity_id": "switch.mic_mute"},
        {"entity_id": "number.wake_threshold"},
    ],
    "controls": {"volume": {"entity_id": "media_player.dot_1"}},
}


def test_stored_shape_is_sanitized():
    users = favorites._clean_users(
        {
            "users": {
                "user-a": {
                    "device-1": [
                        "switch.mic_mute",
                        "switch.mic_mute",
                        "not an id",
                        5,
                        "a.b.c",
                        "number.wake_threshold",
                    ],
                    "bad device!": ["switch.mic_mute"],
                    "device-2": "not a list",
                },
                "bad user!": {"device-1": []},
                "user-b": "not a device map",
            }
        }
    )
    assert users == {
        "user-a": {"device-1": ["switch.mic_mute", "number.wake_threshold"]}
    }
    assert favorites._clean_users(None) == {}
    assert favorites._clean_users({"users": []}) == {}


async def test_favorites_persist_per_user_and_reload(hass, hass_storage):
    await favorites.async_load(hass)
    assert favorites.favorites_for(hass, "user-a") == {}

    await favorites.async_set_favorites(
        hass, "user-a", "device-1", ["switch.mic_mute", "switch.mic_mute"]
    )
    await favorites.async_set_favorites(hass, "user-b", "device-1", [])
    await favorites.async_set_favorites(
        hass, "user-a", "device-2", ["media_player.dot_1"]
    )

    assert favorites.favorites_for(hass, "user-a") == {
        "device-1": ["switch.mic_mute"],
        "device-2": ["media_player.dot_1"],
    }
    assert favorites.favorites_for(hass, "user-b") == {"device-1": []}
    assert favorites.favorites_for(hass, "user-c") == {}

    # Callers receive copies, not the live store.
    favorites.favorites_for(hass, "user-a")["device-1"].append("switch.other")
    assert favorites.favorites_for(hass, "user-a")["device-1"] == ["switch.mic_mute"]

    # A restart/reload reads the same per-user lists back from storage.
    hass.data.pop(DOMAIN)
    await favorites.async_load(hass)
    assert favorites.favorites_for(hass, "user-a") == {
        "device-1": ["switch.mic_mute"],
        "device-2": ["media_player.dot_1"],
    }
    assert favorites.favorites_for(hass, "user-b") == {"device-1": []}
    assert favorites.favorites_for(hass, "user-c") == {}
    assert "user-b" in hass_storage[favorites.STORAGE_KEY]["data"]["users"]


async def test_rejects_unsupported_scope(hass, hass_storage):
    await favorites.async_load(hass)
    with pytest.raises(ValueError):
        await favorites.async_set_favorites(hass, "", "device-1", [])
    with pytest.raises(ValueError):
        await favorites.async_set_favorites(hass, "user-a", "not a device", [])
    with pytest.raises(ValueError):
        await favorites.async_set_favorites(hass, "user-a", "device-1", "switch.x")


async def _client(hass, hass_ws_client, user):
    refresh = await hass.auth.async_create_refresh_token(user, "http://fixture.local")
    return await hass_ws_client(
        hass, access_token=hass.auth.async_create_access_token(refresh)
    )


async def test_websocket_favorites_are_per_user(hass, hass_ws_client, hass_storage):
    await favorites.async_load(hass)
    hass.data[DOMAIN].update(active=True, subscriptions=set())
    websocket_api.async_register_command(hass, ws_set_favorites)
    websocket_api.async_register_command(hass, ws_subscribe)
    user_a = await hass.auth.async_create_user("Browser A", group_ids=[GROUP_ID_ADMIN])
    user_b = await hass.auth.async_create_user("Browser B", group_ids=[GROUP_ID_ADMIN])
    client_a = await _client(hass, hass_ws_client, user_a)
    client_b = await _client(hass, hass_ws_client, user_b)

    with patch(
        "custom_components.echo_unified.websocket.snapshot",
        return_value={"devices": [DEVICE]},
    ):
        for client in (client_a, client_b):
            await client.send_json({"id": 1, "type": f"{DOMAIN}/subscribe"})
            assert (await client.receive_json())["success"] is True
            event = await client.receive_json()
            assert event["event"]["favorites"] == {}

        await client_a.send_json(
            {
                "id": 2,
                "type": f"{DOMAIN}/set_favorites",
                "device_id": "device-1",
                "entity_ids": ["switch.mic_mute", "media_player.dot_1"],
            }
        )
        result = await client_a.receive_json()
        assert result["success"] is True
        assert result["result"]["entity_ids"] == [
            "switch.mic_mute",
            "media_player.dot_1",
        ]
        assert favorites.favorites_for(hass, user_a.id) == {
            "device-1": ["switch.mic_mute", "media_player.dot_1"]
        }
        assert favorites.favorites_for(hass, user_b.id) == {}

        # The saved event refreshes each subscription with its own user's list.
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
        await hass.async_block_till_done()
        event_a = await client_a.receive_json()
        event_b = await client_b.receive_json()
        assert event_a["event"]["favorites"] == {
            "device-1": ["switch.mic_mute", "media_player.dot_1"]
        }
        assert event_b["event"]["favorites"] == {}

        # Only entities discovered on that device can be starred.
        await client_a.send_json(
            {
                "id": 3,
                "type": f"{DOMAIN}/set_favorites",
                "device_id": "device-1",
                "entity_ids": ["switch.elsewhere"],
            }
        )
        rejected = await client_a.receive_json()
        assert rejected["success"] is False
        assert rejected["error"]["code"] == "invalid_entity"
        assert favorites.favorites_for(hass, user_a.id) == {
            "device-1": ["switch.mic_mute", "media_player.dot_1"]
        }

    for cancel in list(hass.data[DOMAIN]["subscriptions"]):
        cancel()


async def test_non_admin_cannot_set_favorites(
    hass, hass_ws_client, hass_read_only_user, hass_storage
):
    await favorites.async_load(hass)
    hass.data[DOMAIN].update(active=True, subscriptions=set())
    websocket_api.async_register_command(hass, ws_set_favorites)
    client = await _client(hass, hass_ws_client, hass_read_only_user)
    with patch(
        "custom_components.echo_unified.websocket.snapshot",
        return_value={"devices": [DEVICE]},
    ):
        await client.send_json(
            {
                "id": 1,
                "type": f"{DOMAIN}/set_favorites",
                "device_id": "device-1",
                "entity_ids": ["switch.mic_mute"],
            }
        )
        result = await client.receive_json()
    assert result["success"] is False
    assert favorites.favorites_for(hass, hass_read_only_user.id) == {}


async def test_concurrent_favorites_keep_both_users_and_devices(hass, hass_storage):
    import asyncio
    from unittest.mock import AsyncMock

    await favorites.async_load(hass)
    saved = []

    async def write(payload):
        await asyncio.sleep(0)
        saved.append(payload)

    with patch.object(favorites, "_store", return_value=AsyncMock(async_save=write)):
        await asyncio.gather(
            *(
                favorites.async_set_favorites(hass, user, device, ["switch.mute"])
                for user, device in [
                    ("alice", "one"),
                    ("bob", "two"),
                    ("alice", "three"),
                ]
            )
        )
    assert saved[-1]["users"] == {
        "alice": {"one": ["switch.mute"], "three": ["switch.mute"]},
        "bob": {"two": ["switch.mute"]},
    }
    assert hass.data[DOMAIN]["favorites"] == saved[-1]["users"]
