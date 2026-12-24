"""Bounded, device-scoped audio writes through existing HA services."""

from __future__ import annotations

import asyncio
import math
import time

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .ha_discovery import snapshot

READBACK_TIMEOUT = 5.0


class ControlError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def resolve(hass, device_id, role):
    if not hass.data.get(DOMAIN, {}).get("active"):
        raise ControlError("not_loaded", "Echo Unified is not loaded.")
    device = next((d for d in snapshot(hass)["devices"] if d["id"] == device_id), None)
    control = device.get("controls", {}).get(role) if device else None
    if not control:
        raise ControlError("unsupported", "This device does not expose that control.")
    if not control.get("writable"):
        raise ControlError("unavailable", control.get("reason", "Control unavailable."))
    return control


def validate(role, value):
    if role == "eq":
        if type(value) is not bool:
            raise ControlError("invalid_value", "Speaker EQ requires on or off.")
        return
    bounds = {"volume": (0, 1), "gain": (0, 6), "bass": (-6, 6), "treble": (-6, 6)}
    if (
        role not in bounds
        or type(value) not in (int, float)
        or not math.isfinite(value)
    ):
        raise ControlError("invalid_value", "A finite numeric value is required.")
    low, high = bounds[role]
    if not low <= value <= high or (role != "volume" and value != int(value)):
        raise ControlError(
            "invalid_value", "Value is outside the supported range or step."
        )


async def set_audio(hass, user, device_id, role, value):
    validate(role, value)
    initial = resolve(hass, device_id, role)
    if (
        not user
        or not user.is_admin
        or not user.permissions.check_entity(initial["entity_id"], POLICY_CONTROL)
    ):
        raise ControlError("unauthorized", "You cannot control this entity.")
    locks = hass.data[DOMAIN].setdefault("audio_locks", {})
    lock = locks.setdefault(device_id, asyncio.Lock())
    if lock.locked():
        raise ControlError("busy", "Another audio change is pending for this device.")
    async with lock:
        control = resolve(hass, device_id, role)
        entity_id = control["entity_id"]
        if not user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise ControlError("unauthorized", "You cannot control this entity.")
        event = asyncio.Event()

        @callback
        def changed(change):
            if change.data.get("entity_id") == entity_id:
                event.set()

        unsubscribe = hass.bus.async_listen("state_changed", changed)
        try:
            domain, service, data = (
                ("switch", "turn_on" if value else "turn_off", {})
                if role == "eq"
                else (
                    ("media_player", "volume_set", {"volume_level": value})
                    if role == "volume"
                    else ("number", "set_value", {"value": value})
                )
            )
            try:
                async with asyncio.timeout(READBACK_TIMEOUT):
                    await hass.services.async_call(
                        domain,
                        service,
                        {"entity_id": entity_id, **data},
                        blocking=True,
                        context=Context(user_id=user.id),
                    )
            except TimeoutError as err:
                raise ControlError(
                    "timeout",
                    "Service timed out; inspect actual state before retrying.",
                ) from err
            except HomeAssistantError as err:
                raise ControlError(
                    "service_failed", "Home Assistant could not apply the change."
                ) from err
            deadline = time.monotonic() + READBACK_TIMEOUT
            while True:
                event.clear()
                actual = resolve(hass, device_id, role)
                if actual["entity_id"] != entity_id:
                    raise ControlError(
                        "mapping_changed",
                        "The control mapping changed; refresh before retrying.",
                    )
                observed = actual.get("value")
                confirmed = (
                    (observed is value)
                    if role == "eq"
                    else (
                        observed is not None
                        and abs(observed - value)
                        <= (1 / 60 + 1e-6 if role == "volume" else 1e-6)
                    )
                )
                if confirmed:
                    return {
                        "device_id": device_id,
                        "role": role,
                        "value": observed,
                        "confirmed": True,
                    }
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ControlError(
                        "timeout",
                        "State readback did not confirm the change; actual state is shown.",
                    )
                try:
                    await asyncio.wait_for(event.wait(), remaining)
                except TimeoutError as err:
                    raise ControlError(
                        "timeout",
                        "State readback did not confirm the change; actual state is shown.",
                    ) from err
        finally:
            unsubscribe()


async def step_volume(hass, user, device_id, direction):
    """Move a device speaker by its native Home Assistant volume step."""
    if direction not in (-1, 1) or type(direction) is not int:
        raise ControlError("invalid_value", "Volume direction must be up or down.")
    initial = resolve(hass, device_id, "volume")
    if not initial.get("step_writable"):
        raise ControlError("unsupported", "This speaker does not expose volume steps.")
    if (
        not user
        or not user.is_admin
        or not user.permissions.check_entity(initial["entity_id"], POLICY_CONTROL)
    ):
        raise ControlError("unauthorized", "You cannot control this entity.")
    locks = hass.data[DOMAIN].setdefault("audio_locks", {})
    lock = locks.setdefault(device_id, asyncio.Lock())
    if lock.locked():
        raise ControlError("busy", "Another audio change is pending for this device.")
    async with lock:
        control = resolve(hass, device_id, "volume")
        if not control.get("step_writable"):
            raise ControlError("unsupported", "This speaker does not expose volume steps.")
        entity_id = control["entity_id"]
        if not user.permissions.check_entity(entity_id, POLICY_CONTROL):
            raise ControlError("unauthorized", "You cannot control this entity.")
        before = control["value"]
        event = asyncio.Event()

        @callback
        def changed(change):
            if change.data.get("entity_id") == entity_id:
                event.set()

        unsubscribe = hass.bus.async_listen("state_changed", changed)
        try:
            try:
                async with asyncio.timeout(READBACK_TIMEOUT):
                    await hass.services.async_call(
                        "media_player",
                        "volume_up" if direction > 0 else "volume_down",
                        {"entity_id": entity_id},
                        blocking=True,
                        context=Context(user_id=user.id),
                    )
            except TimeoutError as err:
                raise ControlError(
                    "timeout", "Service timed out; inspect actual state before retrying."
                ) from err
            except HomeAssistantError as err:
                raise ControlError(
                    "service_failed", "Home Assistant could not apply the change."
                ) from err
            deadline = time.monotonic() + READBACK_TIMEOUT
            while True:
                event.clear()
                actual = resolve(hass, device_id, "volume")
                if actual["entity_id"] != entity_id:
                    raise ControlError(
                        "mapping_changed",
                        "The control mapping changed; refresh before retrying.",
                    )
                observed = actual.get("value")
                moved = observed is not None and (
                    observed > before + 1e-6
                    if direction > 0
                    else observed < before - 1e-6
                )
                if moved:
                    return {
                        "device_id": device_id,
                        "role": "volume",
                        "value": observed,
                        "confirmed": True,
                    }
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ControlError(
                        "timeout", "State readback did not confirm the volume step."
                    )
                try:
                    await asyncio.wait_for(event.wait(), remaining)
                except TimeoutError as err:
                    raise ControlError(
                        "timeout", "State readback did not confirm the volume step."
                    ) from err
        finally:
            unsubscribe()
