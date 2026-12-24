"""Exercise real HA services/context with synthetic device state."""

import asyncio
from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.echo_unified.control import (
    ControlError,
    set_audio,
    step_volume,
    validate,
)


@pytest.fixture
def audio(hass):
    hass.data["echo_unified"] = {"active": True}
    hass.states.async_set("number.gain", "2")

    def snapshot(_hass):
        return {
            "devices": [
                {
                    "id": "dot",
                    "controls": {
                        "gain": {
                            "entity_id": "number.gain",
                            "writable": True,
                            "available": True,
                            "value": float(hass.states.get("number.gain").state),
                        }
                    },
                }
            ]
        }

    with patch("custom_components.echo_unified.control.snapshot", snapshot):
        yield


@pytest.mark.parametrize(
    "role,value",
    [
        ("gain", 7),
        ("gain", True),
        ("gain", 1.5),
        ("eq", 1),
        ("volume", float("nan")),
        ("volume", 1.01),
        ("treble", -7),
    ],
)
def test_invalid_values_rejected(role, value):
    with pytest.raises(ControlError):
        validate(role, value)


async def test_service_context_and_confirmed_change(hass, hass_admin_user, audio):
    async def handle(call):
        assert call.context.user_id == hass_admin_user.id
        assert call.data["entity_id"] == "number.gain"
        hass.states.async_set("number.gain", str(call.data["value"]))

    hass.services.async_register("number", "set_value", handle)
    result = await set_audio(hass, hass_admin_user, "dot", "gain", 3)
    assert result["confirmed"] and result["value"] == 3


async def test_unconfirmed_state_times_out(hass, hass_admin_user, audio):
    async def handle(call):
        pass

    hass.services.async_register("number", "set_value", handle)
    with (
        patch("custom_components.echo_unified.control.READBACK_TIMEOUT", 0.02),
        pytest.raises(ControlError, match="readback") as err,
    ):
        await set_audio(hass, hass_admin_user, "dot", "gain", 3)
    assert err.value.code == "timeout"


async def test_service_failure_is_not_success(hass, hass_admin_user, audio):
    async def handle(call):
        raise HomeAssistantError("private backend error")

    hass.services.async_register("number", "set_value", handle)
    with pytest.raises(ControlError) as err:
        await set_audio(hass, hass_admin_user, "dot", "gain", 3)
    assert err.value.code == "service_failed"
    assert "private" not in str(err.value)


async def test_wrong_device_and_nonadmin_never_call_services(
    hass, hass_admin_user, hass_read_only_user, audio
):
    calls = []

    async def handle(call):
        calls.append(call)

    hass.services.async_register("number", "set_value", handle)
    with pytest.raises(ControlError):
        await set_audio(hass, hass_admin_user, "other-dot", "gain", 3)
    with pytest.raises(ControlError) as err:
        await set_audio(hass, hass_read_only_user, "dot", "gain", 3)
    assert err.value.code == "unauthorized"
    assert calls == []


async def test_pending_change_blocks_second_write(hass, hass_admin_user, audio):
    started, finish = asyncio.Event(), asyncio.Event()

    async def handle(call):
        started.set()
        await finish.wait()
        hass.states.async_set("number.gain", str(call.data["value"]))

    hass.services.async_register("number", "set_value", handle)
    task = asyncio.create_task(set_audio(hass, hass_admin_user, "dot", "gain", 3))
    await started.wait()
    try:
        with pytest.raises(ControlError) as err:
            await set_audio(hass, hass_admin_user, "dot", "gain", 4)
        assert err.value.code == "busy"
    finally:
        finish.set()
        await task


async def test_native_volume_step_uses_service_context_and_readback(
    hass, hass_admin_user
):
    hass.data["echo_unified"] = {"active": True}
    hass.states.async_set("media_player.speaker", "idle", {"volume_level": 0.4})

    def snapshot(_hass):
        return {
            "devices": [
                {
                    "id": "dot",
                    "controls": {
                        "volume": {
                            "entity_id": "media_player.speaker",
                            "writable": True,
                            "step_writable": True,
                            "available": True,
                            "value": hass.states.get(
                                "media_player.speaker"
                            ).attributes["volume_level"],
                        }
                    },
                }
            ]
        }

    async def volume_up(call):
        assert call.context.user_id == hass_admin_user.id
        assert call.data["entity_id"] == "media_player.speaker"
        hass.states.async_set(
            "media_player.speaker", "idle", {"volume_level": 0.4333333}
        )

    hass.services.async_register("media_player", "volume_up", volume_up)
    with patch("custom_components.echo_unified.control.snapshot", snapshot):
        result = await step_volume(hass, hass_admin_user, "dot", 1)
    assert result["confirmed"] and result["value"] == pytest.approx(0.4333333)


async def test_volume_step_requires_declared_capability(hass, hass_admin_user):
    hass.data["echo_unified"] = {"active": True}
    with patch(
        "custom_components.echo_unified.control.snapshot",
        return_value={
            "devices": [
                {
                    "id": "dot",
                    "controls": {
                        "volume": {
                            "entity_id": "media_player.speaker",
                            "writable": True,
                            "step_writable": False,
                            "available": True,
                            "value": 0.4,
                        }
                    },
                }
            ]
        },
    ), pytest.raises(ControlError) as err:
        await step_volume(hass, hass_admin_user, "dot", 1)
    assert err.value.code == "unsupported"
