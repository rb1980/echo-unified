"""EchoLocal-inspired independent read-only fleet integration."""

from pathlib import Path

from homeassistant.components import frontend as ha_frontend
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig

from .const import DOMAIN, FRONTEND_PATH, PANEL_PATH, TITLE
from .favorites import async_load as async_load_favorites
from .show_bindings import load_links
from .websocket import (
    ws_set_admin_url,
    ws_set_audio,
    ws_set_entity,
    ws_set_favorites,
    ws_show_command,
    ws_step_volume,
    ws_subscribe,
)


async def async_setup_entry(hass, entry):
    data = hass.data.setdefault(DOMAIN, {"registered": False, "subscriptions": set()})
    data["show_links"] = await hass.async_add_executor_job(
        load_links, hass.config.path("echo_unified_shows.json")
    )
    if not data["registered"]:
        await async_load_favorites(hass)
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    FRONTEND_PATH,
                    str(Path(__file__).parent / "frontend"),
                    cache_headers=False,
                )
            ]
        )
        websocket_api.async_register_command(hass, ws_subscribe)
        websocket_api.async_register_command(hass, ws_set_audio)
        websocket_api.async_register_command(hass, ws_step_volume)
        websocket_api.async_register_command(hass, ws_show_command)
        websocket_api.async_register_command(hass, ws_set_entity)
        websocket_api.async_register_command(hass, ws_set_admin_url)
        websocket_api.async_register_command(hass, ws_set_favorites)
        data["registered"] = True
    data["active"] = True
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="echo-unified-panel",
        module_url=f"{FRONTEND_PATH}/panel.js?v=0.5.18",
        sidebar_title=TITLE,
        sidebar_icon="mdi:speaker-multiple",
        embed_iframe=False,
        require_admin=True,
    )
    return True


async def async_unload_entry(hass, entry):
    data = hass.data[DOMAIN]
    data["active"] = False
    for cancel in list(data["subscriptions"]):
        cancel()
    ha_frontend.async_remove_panel(hass, PANEL_PATH)
    return True
