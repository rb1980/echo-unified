"""Device-scoped Echo Show controls. Never use a display name as a service target."""

import asyncio
import math

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components.device_automation import action as device_action
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .control import ControlError
from .show_bindings import resolve_links

SHOWS = {("amzn", "echo show 8"), ("amazon", "echo show 8 (2nd generation)")}
TIMEOUT = 5.0


def verified_links(hass, links):
    """Only accept explicit active registry associations and unique targets."""
    devices, entities = dr.async_get(hass), er.async_get(hass)
    result = {}
    for root, targets in resolve_links(links, entities.entities.values()).items():
        device = devices.async_get(root)
        if not device or device.disabled_by:
            continue
        model = tuple(
            (v or "").strip().casefold() for v in (device.manufacturer, device.model)
        )
        entry = hass.config_entries.async_get_entry(device.config_entry_id)
        if (
            model not in SHOWS
            or not entry
            or entry.domain != "mobile_app"
            or entry.disabled_by
        ):
            continue
        result[root] = {}
        for role, entity_id in targets.items():
            entity = entities.async_get(entity_id)
            owner = devices.async_get(entity.device_id)
            if (
                not owner
                or owner.disabled_by
                or owner.config_entry_id != entity.config_entry_id
            ):
                continue
            source = hass.config_entries.async_get_entry(owner.config_entry_id)
            if source and source.domain == entity.platform and not source.disabled_by:
                result[root][role] = entity_id
    return result


def _player(state):
    if not state or state.state in ("unknown", "unavailable", "off"):
        raise ControlError("unavailable", "Player unavailable.")
    attrs = state.attributes
    members = attrs.get("group_members", [])
    if not isinstance(members, (list, tuple)) or any(
        x != state.entity_id for x in members
    ):
        raise ControlError("grouped", "Ungroup the player before changing audio.")
    return attrs


def _level(attrs):
    level = attrs.get("volume_level")
    if (
        type(level) not in (int, float)
        or not math.isfinite(level)
        or not 0 <= level <= 1
    ):
        raise ControlError("unavailable", "No valid volume reading.")
    return level


async def _audio(hass, context, target, action):
    attrs = _player(hass.states.get(target))
    features = attrs.get("supported_features", 0)
    mute = action == "mute"
    if not isinstance(features, int) or not features & (8 if mute else 1024):
        raise ControlError("unsupported", "Player does not support this control.")
    payload = {"entity_id": target}
    if mute:
        old = attrs.get("is_volume_muted")
        if type(old) is not bool:
            raise ControlError("unavailable", "Unknown mute state.")
        payload["is_volume_muted"] = not old
    else:
        old = _level(attrs)
        if old == (1 if action == "up" else 0):
            raise ControlError("limit", "Volume is already at the limit.")
    await hass.services.async_call(
        "media_player", "volume_" + action, payload, blocking=True, context=context
    )
    while True:
        now = _player(hass.states.get(target))
        if mute:
            if now.get("is_volume_muted") is (not old):
                return {"muted": not old}
        else:
            level = _level(now)
            if (action == "up" and level > old) or (action == "down" and level < old):
                return {"level": level}
        await asyncio.sleep(0.1)


async def _wake(hass, context, root, role, target):
    state = hass.states.get(target)
    if not state or state.state == "unavailable":
        raise ControlError("unavailable", "Assistant unavailable.")
    if role == "wake":
        await hass.services.async_call(
            "button", "press", {"entity_id": target}, blocking=True, context=context
        )
    else:
        # HA resolves this device's push registration. The entity-only notify
        # service cannot carry Android command data. Never guess a fallback.
        await device_action.async_call_action_from_config(
            hass,
            {
                "domain": "mobile_app",
                "type": "notify",
                "device_id": root,
                "message": "command_activity",
                "data": {
                    "intent_action": "android.intent.action.ASSIST",
                    "intent_package_name": "io.homeassistant.companion.android.minimal",
                },
            },
            {},
            context,
        )
    return {"requested": True}


async def show_command(hass, user, device_id, action, expected_entity):
    data = hass.data.get(DOMAIN, {})
    if not data.get("active"):
        raise ControlError("not_loaded", "Echo Unified is not loaded.")
    if not user or not user.is_admin:
        raise ControlError("unauthorized", "Administrator access required.")
    row = data.get("show_links", {}).get(device_id)
    if row is None or action not in ("mute", "down", "up", "action"):
        raise ControlError("unsupported", "Unrecognized Show or operation.")
    lock = data.setdefault("audio_locks", {}).setdefault(device_id, asyncio.Lock())
    if lock.locked():
        raise ControlError("busy", "A command is pending for this Show.")
    async with lock:
        role = (
            "player" if action != "action" else ("wake" if "wake" in row else "notify")
        )
        target = verified_links(hass, {device_id: row}).get(device_id, {}).get(role)
        if not target or target != expected_entity:
            raise ControlError(
                "unavailable", "Binding changed or unavailable. Refresh discovery."
            )
        if not user.permissions.check_entity(target, POLICY_CONTROL):
            raise ControlError("unauthorized", "You cannot control this entity.")
        context = Context(user_id=user.id)
        try:
            async with asyncio.timeout(TIMEOUT):
                if role == "player":
                    return await _audio(hass, context, target, action)
                return await _wake(hass, context, device_id, role, target)
        except TimeoutError as err:
            raise ControlError(
                "timeout", "Command not confirmed. Check device state."
            ) from err
        except (HomeAssistantError, KeyError, ImportError) as err:
            raise ControlError("failed", "Show command unavailable or failed.") from err
