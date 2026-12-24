"""Generic typed-entity service adapter using freshly discovered metadata."""

import asyncio
import math

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .control import ControlError
from .ha_discovery import snapshot

TIMEOUT = 5.0


def resolve(hass, device_id, entity_id):
    if not hass.data.get(DOMAIN, {}).get("active"):
        raise ControlError("not_loaded", "Echo Unified is not loaded.")
    device = next((d for d in snapshot(hass)["devices"] if d["id"] == device_id), None)
    entity = (
        next((e for e in device["entities"] if e["entity_id"] == entity_id), None)
        if device
        else None
    )
    if not entity or device["runtime"] == "unknown":
        raise ControlError(
            "unsupported", "Entity is not a recognized member of this device."
        )
    # Preserve enhanced audio bounds, EQ dependencies and availability checks.
    role = next(
        (role for role, c in device["controls"].items() if c["entity_id"] == entity_id),
        None,
    )
    if role:
        raise ControlError("audio_control", "Use the speaker control for this setting.")
    if not entity.get("ui", {}).get("writable"):
        raise ControlError(
            "unavailable", "Entity is hidden, disabled, unavailable or unsupported."
        )
    return entity


def operation(entity, value):
    domain, ui = entity["domain"], entity["ui"]
    if domain == "button" and value is True:
        return "press", {}
    if domain in ("switch", "light") and type(value) is bool:
        return "turn_on" if value else "turn_off", {}
    if domain == "select" and isinstance(value, str) and value in ui.get("options", []):
        return "select_option", {"option": value}
    if (
        domain == "number"
        and type(value) in (int, float)
        and ui["min"] <= value <= ui["max"]
    ):
        steps = (value - ui["min"]) / ui["step"]
        if not math.isfinite(steps) or not math.isclose(
            steps, round(steps), rel_tol=0, abs_tol=1e-6
        ):
            raise ControlError("invalid_value", "Value does not match the entity step.")
        return "set_value", {"value": value}
    raise ControlError(
        "invalid_value",
        "Value does not match the entity's type, choices or range/step.",
    )


async def set_entity(hass, user, device_id, entity_id, value):
    if (
        not user
        or not user.is_admin
        or not user.permissions.check_entity(entity_id, POLICY_CONTROL)
    ):
        raise ControlError("unauthorized", "You cannot control this entity.")
    entity = resolve(hass, device_id, entity_id)
    locks = hass.data[DOMAIN].setdefault("audio_locks", {})
    lock = locks.setdefault(device_id, asyncio.Lock())
    if lock.locked():
        raise ControlError("busy", "Another change is pending for this device.")
    async with lock:
        entity = resolve(hass, device_id, entity_id)
        service, data = operation(entity, value)
        event = asyncio.Event()

        @callback
        def changed(change):
            if change.data.get("entity_id") == entity_id:
                event.set()

        unsub = hass.bus.async_listen("state_changed", changed)
        try:
            async with asyncio.timeout(TIMEOUT):
                await hass.services.async_call(
                    entity["domain"],
                    service,
                    {"entity_id": entity_id, **data},
                    blocking=True,
                    context=Context(user_id=user.id),
                )
                if entity["domain"] == "button":
                    return {
                        "entity_id": entity_id,
                        "device_id": device_id,
                        "executed": True,
                    }
                while True:
                    event.clear()
                    actual = resolve(hass, device_id, entity_id)
                    current = actual["ui"].get("value")
                    matched = (
                        (type(current) is bool and current is value)
                        if entity["domain"] in ("switch", "light")
                        else current == value
                    )
                    if matched:
                        return {
                            "entity_id": entity_id,
                            "device_id": device_id,
                            "confirmed": True,
                            "value": current,
                        }
                    await event.wait()
        except TimeoutError as err:
            raise ControlError(
                "timeout",
                "Change was not confirmed; inspect actual state before retrying.",
            ) from err
        except HomeAssistantError as err:
            raise ControlError(
                "service_failed", "Home Assistant could not apply the change."
            ) from err
        finally:
            unsub()
