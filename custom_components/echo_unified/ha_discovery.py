"""Collect existing HA connections without reading another integration's secrets.

Native object ID join adapted from EchoLocal entities.py, Copyright (c) 2026
Yuri Gelfand, MIT; see the package's EchoLocal-LICENSE.
"""

from aioesphomeapi import build_device_unique_id
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .discovery import compose_fleet, fleet_groups
from .entity_ui import describe, organize
from .native_admin import describe_admin, safe_url

_STATE_ATTRIBUTES = (
    "min",
    "max",
    "step",
    "mode",
    "options",
    "unit_of_measurement",
    "device_class",
    "supported_features",
    "volume_level",
)


def snapshot(hass):
    device_registry = dr.async_get(hass)
    registry = er.async_get(hass)
    entries = {e.entry_id: e for e in hass.config_entries.async_entries()}
    registry_devices = list(device_registry.devices)
    devices = [
        {
            "id": d.id,
            "config_entry_id": d.config_entry_id,
            "name": d.name,
            "name_by_user": d.name_by_user,
            "manufacturer": d.manufacturer,
            "model": d.model,
            "sw_version": d.sw_version,
            "configuration_url": d.configuration_url,
            "area_id": d.area_id,
            "via_device_id": d.via_device_id,
            "disabled_by": d.disabled_by,
            "integration_domains": (
                [entries[d.config_entry_id].domain]
                if d.config_entry_id in entries
                else []
            ),
        }
        for d in registry_devices
    ]
    declared = {}
    connections = {}
    for entry in hass.config_entries.async_entries("esphome"):
        data = getattr(entry, "runtime_data", None)
        info = getattr(data, "device_info", None)
        if info is None:
            continue
        client = getattr(data, "client", None)
        connection = {
            "host": getattr(client, "connected_address", None)
            or getattr(client, "address", None),
            **{
                key: getattr(info, key, None)
                for key in (
                    "project_name",
                    "project_version",
                    "esphome_version",
                    "webserver_port",
                )
            },
        }
        entry_device_ids = {
            device.id
            for device in dr.async_entries_for_config_entry(
                device_registry, entry.entry_id
            )
        }
        for device in devices:
            if device["id"] in entry_device_ids:
                connections.setdefault(device["id"], []).append(connection)
                device["project_names"] = [
                    c["project_name"]
                    for c in connections[device["id"]]
                    if c["project_name"]
                ]
        native = {
            build_device_unique_id(info.mac_address, entity): entity.object_id
            for group in getattr(data, "info", {}).values()
            for entity in group.values()
        }
        for registered in er.async_entries_for_config_entry(registry, entry.entry_id):
            if registered.unique_id in native:
                declared[registered.entity_id] = native[registered.unique_id]
    groups = fleet_groups(devices)
    owners = {d["id"]: d["config_entry_id"] for group in groups.values() for d in group}
    entities = [
        {
            "entity_id": e.entity_id,
            "device_id": e.device_id,
            "original_name": e.original_name,
            "disabled_by": e.disabled_by,
            "hidden_by": e.hidden_by,
            "entity_category": e.entity_category,
        }
        for e in registry.entities.values()
        if e.device_id in owners and e.config_entry_id == owners[e.device_id]
    ]
    states = {}
    for entity in entities:
        if entity["disabled_by"] or entity["hidden_by"]:
            continue
        state = hass.states.get(entity["entity_id"])
        if state is not None:
            states[state.entity_id] = {
                "state": state.state,
                "attributes": {
                    key: state.attributes[key]
                    for key in _STATE_ATTRIBUTES
                    if key in state.attributes
                },
            }
    fleet = compose_fleet(devices, entities, states, declared, groups=groups)
    for device in fleet:
        for entity in device["entities"]:
            entity["ui"] = describe(entity, states.get(entity["entity_id"]))
        organize(device)
        root = next(d for d in devices if d["id"] == device["id"])
        device["native_admin"] = describe_admin(
            device, root, connections.get(device["id"], [])
        )
        admin_entries = hass.config_entries.async_entries("echo_unified")
        override = (
            admin_entries[0].options.get("admin_urls", {}).get(device["id"])
            if len(admin_entries) == 1
            else None
        )
        if override and (url := safe_url(override)):
            device["native_admin"].update(url=url, url_source="user_configured")
    return {
        "devices": fleet,
        "discovery": "existing_ha_registries",
        "access": "read_only",
    }
