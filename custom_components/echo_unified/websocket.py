"""Admin-only, read-only discovery subscription, with coalesced registry updates."""

from time import monotonic

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later

from .const import DOMAIN
from .favorites import (
    MAX_FAVORITES_PER_DEVICE,
    async_set_favorites,
    favorites_for,
)
from .ha_discovery import snapshot
from .show_control import verified_links

_SNAPSHOT_DEBOUNCE_SECONDS = 0.5
# Limits unsolicited discovery pushes only. set_audio/set_entity below are
# request/response commands and continue directly to their HA service handlers.
_SNAPSHOT_MIN_INTERVAL_SECONDS = 3.0


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@websocket_api.require_admin
@callback
def ws_subscribe(hass, connection, msg):
    if not hass.data.get(DOMAIN, {}).get("active"):
        connection.send_error(msg["id"], "not_loaded", "Echo Unified is not loaded")
        return
    pending = None
    entity_ids = set()
    last_sent = 0.0

    @callback
    def send(_now=None):
        nonlocal pending, entity_ids, last_sent
        pending = None
        data = snapshot(hass)
        if links := hass.data[DOMAIN].get("show_links"):
            data["show_links"] = verified_links(hass, links)
        data["favorites"] = favorites_for(hass, connection.user.id)
        entity_ids = {e["entity_id"] for d in data["devices"] for e in d["entities"]}
        connection.send_message(websocket_api.event_message(msg["id"], data))
        last_sent = monotonic()

    @callback
    def changed(event):
        nonlocal pending
        if (
            event.event_type == "state_changed"
            and event.data.get("entity_id") not in entity_ids
        ):
            return
        if pending is None:
            remaining = last_sent + _SNAPSHOT_MIN_INTERVAL_SECONDS - monotonic()
            delay = max(_SNAPSHOT_DEBOUNCE_SECONDS, remaining)
            pending = async_call_later(hass, delay, send)

    listeners = [
        hass.bus.async_listen(event, changed)
        for event in (
            "device_registry_updated",
            "entity_registry_updated",
            "state_changed",
            "component_loaded",
            "echo_unified_admin_updated",
        )
    ]

    @callback
    def cancel():
        nonlocal pending
        for unsub in listeners:
            unsub()
        if pending:
            pending()
            pending = None
        hass.data[DOMAIN]["subscriptions"].discard(cancel)

    connection.subscriptions[msg["id"]] = cancel
    hass.data[DOMAIN]["subscriptions"].add(cancel)
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_audio",
        vol.Required("device_id"): str,
        vol.Required("role"): vol.In(("volume", "gain", "eq", "bass", "treble")),
        vol.Required("value"): vol.Any(bool, int, float),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_audio(hass, connection, msg):
    from .control import ControlError, set_audio

    try:
        result = await set_audio(
            hass, connection.user, msg["device_id"], msg["role"], msg["value"]
        )
    except ControlError as err:
        connection.send_error(msg["id"], err.code, str(err))
    else:
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/step_volume",
        vol.Required("device_id"): str,
        vol.Required("direction"): vol.In((-1, 1)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_step_volume(hass, connection, msg):
    from .control import ControlError, step_volume

    try:
        result = await step_volume(
            hass, connection.user, msg["device_id"], msg["direction"]
        )
    except ControlError as err:
        connection.send_error(msg["id"], err.code, str(err))
    else:
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_entity",
        vol.Required("device_id"): str,
        vol.Required("entity_id"): str,
        vol.Required("value"): vol.Any(bool, int, float, str),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_entity(hass, connection, msg):
    from .control import ControlError
    from .entity_control import set_entity

    try:
        result = await set_entity(
            hass, connection.user, msg["device_id"], msg["entity_id"], msg["value"]
        )
    except ControlError as err:
        connection.send_error(msg["id"], err.code, str(err))
    else:
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_admin_url",
        vol.Required("device_id"): str,
        vol.Required("url"): str,
    }
)
@websocket_api.require_admin
@callback
def ws_set_admin_url(hass, connection, msg):
    from .native_admin import safe_url

    if not hass.data.get(DOMAIN, {}).get("active"):
        connection.send_error(msg["id"], "not_loaded", "Echo Unified is not loaded")
        return
    entries = hass.config_entries.async_entries(DOMAIN)
    if len(entries) != 1 or not any(
        d["id"] == msg["device_id"] for d in snapshot(hass)["devices"]
    ):
        connection.send_error(
            msg["id"], "unsupported", "Device is no longer discovered"
        )
        return
    url = safe_url(msg["url"]) if msg["url"] else None
    if msg["url"] and (not url or url.startswith("/")):
        connection.send_error(
            msg["id"],
            "invalid_url",
            "Use an HTTP or HTTPS URL without credentials, query parameters or fragments",
        )
        return
    urls = dict(entries[0].options.get("admin_urls", {}))
    if url:
        urls[msg["device_id"]] = url
    else:
        urls.pop(msg["device_id"], None)
    hass.config_entries.async_update_entry(
        entries[0], options={**entries[0].options, "admin_urls": urls}
    )
    hass.bus.async_fire("echo_unified_admin_updated")
    connection.send_result(msg["id"], {"saved": True})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_favorites",
        vol.Required("device_id"): str,
        vol.Required("entity_ids"): vol.All(
            [str], vol.Length(max=MAX_FAVORITES_PER_DEVICE)
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_favorites(hass, connection, msg):
    """Replace the signed-in administrator's starred controls for one device."""
    if not hass.data.get(DOMAIN, {}).get("active"):
        connection.send_error(msg["id"], "not_loaded", "Echo Unified is not loaded")
        return
    device = next(
        (d for d in snapshot(hass)["devices"] if d["id"] == msg["device_id"]), None
    )
    if device is None:
        connection.send_error(
            msg["id"], "unsupported", "Device is no longer discovered"
        )
        return
    allowed = {e["entity_id"] for e in device["entities"]}
    allowed.update(c["entity_id"] for c in device["controls"].values())
    if any(entity_id not in allowed for entity_id in msg["entity_ids"]):
        connection.send_error(
            msg["id"],
            "invalid_entity",
            "Only controls discovered on this device can be starred",
        )
        return
    try:
        saved = await async_set_favorites(
            hass, connection.user.id, msg["device_id"], msg["entity_ids"]
        )
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_favorites", str(err))
        return
    # Each subscription sends its own user's list, so this only refreshes stars.
    hass.bus.async_fire("echo_unified_admin_updated")
    connection.send_result(msg["id"], {"saved": True, "entity_ids": saved})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/show_command",
        vol.Required("device_id"): str,
        vol.Required("action"): vol.In(("mute", "up", "down", "action")),
        vol.Required("expected_entity"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_show_command(hass, connection, msg):
    from .control import ControlError
    from .show_control import show_command

    try:
        result = await show_command(
            hass,
            connection.user,
            msg["device_id"],
            msg["action"],
            msg["expected_entity"],
        )
    except ControlError as err:
        connection.send_error(msg["id"], err.code, str(err))
    else:
        connection.send_result(msg["id"], result)
