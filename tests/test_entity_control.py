from unittest.mock import patch

import pytest

from custom_components.echo_unified.control import ControlError
from custom_components.echo_unified.entity_control import set_entity


@pytest.fixture
def generic(hass):
    hass.data["echo_unified"] = {"active": True}
    hass.states.async_set("number.new_setting", "2")

    def snapshot(_hass):
        return {
            "devices": [
                {
                    "id": "dot",
                    "runtime": "techo5",
                    "controls": {},
                    "entities": [
                        {
                            "entity_id": "number.new_setting",
                            "domain": "number",
                            "ui": {
                                "widget": "number",
                                "writable": True,
                                "min": 0,
                                "max": 5,
                                "step": 0.5,
                                "value": float(
                                    hass.states.get("number.new_setting").state
                                ),
                            },
                        }
                    ],
                }
            ]
        }

    with patch("custom_components.echo_unified.entity_control.snapshot", snapshot):
        yield


async def test_unknown_native_number_service_and_readback(
    hass, hass_admin_user, generic
):
    async def handle(call):
        assert call.context.user_id == hass_admin_user.id
        hass.states.async_set(call.data["entity_id"], str(call.data["value"]))

    hass.services.async_register("number", "set_value", handle)
    result = await set_entity(hass, hass_admin_user, "dot", "number.new_setting", 3.5)
    assert result["confirmed"] and result["value"] == 3.5


async def test_wrong_device_invalid_step_nonadmin_and_hidden_never_write(
    hass, hass_admin_user, hass_read_only_user, generic
):
    calls = []

    async def handle(call):
        calls.append(call)

    hass.services.async_register("number", "set_value", handle)
    for user, device, value in [
        (hass_admin_user, "other", 3),
        (hass_admin_user, "dot", 3.2),
        (hass_read_only_user, "dot", 3),
    ]:
        with pytest.raises(ControlError):
            await set_entity(hass, user, device, "number.new_setting", value)
    assert not calls
    with (
        patch(
            "custom_components.echo_unified.entity_control.resolve",
            side_effect=ControlError("unavailable", "Hidden entity"),
        ),
        pytest.raises(ControlError),
    ):
        await set_entity(hass, hass_admin_user, "dot", "number.new_setting", 3)
    assert not calls


async def test_generic_write_cannot_bypass_audio_dependencies(
    hass, hass_admin_user, generic
):
    with patch(
        "custom_components.echo_unified.entity_control.snapshot",
        return_value={
            "devices": [
                {
                    "id": "dot",
                    "runtime": "techo5",
                    "entities": [{"entity_id": "number.new_setting"}],
                    "controls": {"bass": {"entity_id": "number.new_setting"}},
                }
            ]
        },
    ):
        with pytest.raises(ControlError) as error:
            await set_entity(hass, hass_admin_user, "dot", "number.new_setting", 3)
        assert error.value.code == "audio_control"


async def test_generic_unconfirmed_change_is_timeout(hass, hass_admin_user, generic):
    async def handle(call):
        pass

    hass.services.async_register("number", "set_value", handle)
    with (
        patch("custom_components.echo_unified.entity_control.TIMEOUT", 0.02),
        pytest.raises(ControlError) as error,
    ):
        await set_entity(hass, hass_admin_user, "dot", "number.new_setting", 3)
    assert error.value.code == "timeout"


async def test_action_calls_button_service_once_without_state_readback(
    hass, hass_admin_user, hass_read_only_user
):
    hass.data["echo_unified"] = {"active": True}
    entity = {
        "entity_id": "button.test_action",
        "domain": "button",
        "ui": {"writable": True},
    }
    fleet = {
        "devices": [
            {"id": "dot", "runtime": "techo5", "controls": {}, "entities": [entity]}
        ]
    }
    calls = []

    async def handle(call):
        calls.append(call)

    hass.services.async_register("button", "press", handle)
    with patch(
        "custom_components.echo_unified.entity_control.snapshot", return_value=fleet
    ):
        result = await set_entity(
            hass, hass_admin_user, "dot", "button.test_action", True
        )
        assert result["executed"] and "confirmed" not in result
        assert len(calls) == 1
        assert calls[0].data == {"entity_id": "button.test_action"}
        assert calls[0].context.user_id == hass_admin_user.id
        for user, device in [(hass_read_only_user, "dot"), (hass_admin_user, "other")]:
            with pytest.raises(ControlError):
                await set_entity(hass, user, device, "button.test_action", True)
        entity["ui"]["writable"] = False
        with pytest.raises(ControlError):
            await set_entity(hass, hass_admin_user, "dot", "button.test_action", True)
        assert len(calls) == 1


async def test_light_toggle_calls_light_service_and_confirms_readback(
    hass, hass_admin_user
):
    hass.data["echo_unified"] = {"active": True}
    hass.states.async_set("light.led_ring", "off")

    def fleet():
        state = hass.states.get("light.led_ring").state
        return {
            "devices": [
                {
                    "id": "dot",
                    "runtime": "techo5",
                    "controls": {},
                    "entities": [
                        {
                            "entity_id": "light.led_ring",
                            "domain": "light",
                            "ui": {
                                "widget": "toggle",
                                "writable": True,
                                "value": state == "on",
                            },
                        }
                    ],
                }
            ]
        }

    async def handle(call):
        assert call.context.user_id == hass_admin_user.id
        hass.states.async_set(call.data["entity_id"], "on")

    hass.services.async_register("light", "turn_on", handle)
    with patch(
        "custom_components.echo_unified.entity_control.snapshot",
        side_effect=lambda _hass: fleet(),
    ):
        result = await set_entity(
            hass, hass_admin_user, "dot", "light.led_ring", True
        )
    assert result["confirmed"] and result["value"] is True
