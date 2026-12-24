"""Show routing through isolated HA registries and fake service handlers."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components import websocket_api
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.echo_unified.const import DOMAIN
from custom_components.echo_unified.control import ControlError
from custom_components.echo_unified.show_control import show_command, verified_links
from custom_components.echo_unified.websocket import ws_show_command


@pytest.fixture
def show(hass):
    def register(domain, platform, key, **kwargs):
        entry = MockConfigEntry(domain=platform)
        entry.add_to_hass(hass)
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(platform, key)},
            name="Same Name",
            **kwargs,
        )
        entity = er.async_get(hass).async_get_or_create(
            domain,
            platform,
            key,
            device_id=device.id,
            config_entry=entry,
            translation_key=key,
        )
        hass.states.async_set(entity.entity_id, "unknown")
        return device.id, entity.entity_id

    root, notify = register(
        "notify", "mobile_app", "notify", manufacturer="Amzn", model="Echo Show 8"
    )
    player, media = register("media_player", "music_assistant", "media_player")
    vaca, wake = register("button", "vaca", "wake")
    row = {"player": player}
    hass.data[DOMAIN] = {"active": True, "show_links": {root: row}}
    hass.states.async_set(
        media,
        "idle",
        {"volume_level": 0.5, "supported_features": 1032, "is_volume_muted": False},
    )
    user = MagicMock(is_admin=True, id="admin")
    user.permissions.check_entity.return_value = True
    return root, row, user, notify, media, vaca, wake


async def test_companion_action_uses_ha_device_routing(hass, show):
    root, _row, user, notify, *_ = show
    new = (
        er.async_get(hass)
        .async_update_entity(notify, new_entity_id="notify.renamed")
        .entity_id
    )
    hass.states.async_set(new, "unknown")
    platform = AsyncMock()
    with patch(
        "homeassistant.components.device_automation.action.async_get_device_automation_platform",
        return_value=platform,
    ):
        assert await show_command(hass, user, root, "action", new) == {
            "requested": True
        }
        args = platform.async_call_action_from_config.await_args
        assert args.args[1] == {
            "domain": "mobile_app",
            "type": "notify",
            "device_id": root,
            "message": "command_activity",
            "data": {
                "intent_action": "android.intent.action.ASSIST",
                "intent_package_name": "io.homeassistant.companion.android.minimal",
            },
        }
        assert args.args[3].user_id == user.id


async def test_missing_mobile_registration_never_falls_back_to_name(hass, show):
    root, _row, user, notify, *_ = show
    with (
        patch(
            "homeassistant.components.device_automation.action.async_call_action_from_config",
            side_effect=HomeAssistantError("unregistered"),
        ),
        patch.object(type(hass.services), "async_call", new_callable=AsyncMock) as call,
    ):
        with pytest.raises(ControlError):
            await show_command(hass, user, root, "action", notify)
        call.assert_not_called()


async def test_vaca_is_explicit_and_never_falls_back(hass, show):
    root, row, user, notify, _media, vaca, wake = show
    row["wake"] = vaca
    with patch.object(
        type(hass.services), "async_call", new_callable=AsyncMock
    ) as call:
        await show_command(hass, user, root, "action", wake)
        assert call.await_args.args == ("button", "press", {"entity_id": wake})
        hass.states.async_set(wake, "unavailable")
        for target in (wake, notify):
            with pytest.raises(ControlError):
                await show_command(hass, user, root, "action", target)
        assert call.await_count == 1


@pytest.mark.parametrize(
    "condition",
    [
        "admin",
        "permission",
        "group",
        "limit",
        "stale",
        "hidden",
        "wrong_model",
        "busy",
        "unloaded",
        "unknown",
        "wrong_owner",
        "feature",
        "state",
    ],
)
async def test_show_rejections_do_not_dispatch(hass, show, condition):
    root, row, user, _notify, media, vaca, _wake = show
    target = media
    if condition == "admin":
        user.is_admin = False
    if condition == "permission":
        user.permissions.check_entity.return_value = False
    if condition == "group":
        hass.states.async_set(
            media,
            "idle",
            {
                "group_members": [media, "media_player.other"],
                "supported_features": 1032,
                "volume_level": 0.5,
            },
        )
    if condition == "limit":
        hass.states.async_set(
            media, "idle", {"supported_features": 1032, "volume_level": 1}
        )
    if condition == "stale":
        target = "media_player.other"
    if condition == "hidden":
        er.async_get(hass).async_update_entity(
            media, hidden_by=er.RegistryEntryHider.USER
        )
    if condition == "wrong_model":
        dr.async_get(hass).async_update_device(root, model="Phone")
    if condition == "busy":
        lock = asyncio.Lock()
        await lock.acquire()
        hass.data[DOMAIN]["audio_locks"] = {root: lock}
    if condition == "unloaded":
        hass.data[DOMAIN]["active"] = False
    if condition == "unknown":
        root = "absent"
    if condition == "wrong_owner":
        row["player"] = vaca
    if condition == "feature":
        hass.states.async_set(media, "idle", {"volume_level": 0.5})
    if condition == "state":
        hass.states.async_set(media, "unavailable")
    with patch.object(
        type(hass.services), "async_call", new_callable=AsyncMock
    ) as call:
        with pytest.raises(ControlError):
            await show_command(hass, user, root, "up", target)
        call.assert_not_called()


@pytest.mark.parametrize("action", ["mute", "up", "down"])
async def test_player_service_readback(hass, show, action):
    root, _row, user, _notify, media, *_ = show
    result = (
        {"muted": True}
        if action == "mute"
        else {"level": 0.6 if action == "up" else 0.4}
    )

    async def dispatch(domain, service, data, blocking, context):
        assert domain == "media_player" and service == "volume_" + action
        assert data["entity_id"] == media and blocking and context.user_id == user.id
        attrs = dict(hass.states.get(media).attributes)
        if action == "mute":
            attrs["is_volume_muted"] = data["is_volume_muted"]
        else:
            attrs["volume_level"] = result["level"]
        hass.states.async_set(media, "idle", attrs)

    with patch.object(type(hass.services), "async_call", side_effect=dispatch):
        assert await show_command(hass, user, root, action, media) == result


async def test_socket_cannot_choose_service(hass, show, hass_ws_client):
    root, row, _user, _notify, media, *_ = show
    assert verified_links(hass, {root: row})[root]["player"] == media
    websocket_api.async_register_command(hass, ws_show_command)
    client = await hass_ws_client(hass)
    await client.send_json(
        {
            "id": 1,
            "type": "echo_unified/show_command",
            "device_id": root,
            "action": "mute",
            "expected_entity": media,
            "service": "other",
        }
    )
    assert not (await client.receive_json())["success"]


async def test_show_websocket_admin_and_context(hass, show, hass_ws_client):
    from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER

    root, row, _, _, _, vaca, wake = show
    row["wake"] = vaca
    websocket_api.async_register_command(hass, ws_show_command)
    message = {
        "id": 1,
        "type": "echo_unified/show_command",
        "device_id": root,
        "action": "action",
        "expected_entity": wake,
    }
    calls = []

    async def record(service):
        calls.append((service.context.user_id, service.data["entity_id"]))

    hass.services.async_register("button", "press", record)
    for group in [GROUP_ID_USER, GROUP_ID_ADMIN]:
        user = await hass.auth.async_create_user("Fixture", group_ids=[group])
        refresh = await hass.auth.async_create_refresh_token(
            user, "https://fixture.example"
        )
        client = await hass_ws_client(
            hass, access_token=hass.auth.async_create_access_token(refresh)
        )
        await client.send_json(message)
        response = await client.receive_json()
        if group == GROUP_ID_USER:
            assert not response["success"] and not calls
        else:
            assert response["result"] == {"requested": True}
            assert calls == [(user.id, wake)]


async def test_show_timeout_releases_lock(hass, show):
    root, _, user, _, media, *_ = show
    with (
        patch("custom_components.echo_unified.show_control.TIMEOUT", 0.01),
        patch.object(type(hass.services), "async_call", new_callable=AsyncMock),
        pytest.raises(ControlError) as err,
    ):
        await show_command(hass, user, root, "mute", media)
    assert err.value.code == "timeout"
    assert not hass.data[DOMAIN]["audio_locks"][root].locked()
