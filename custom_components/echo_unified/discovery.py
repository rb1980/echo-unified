"""Read-only fleet composition, inspired by EchoLocal satellite.ts/entities.py.

Inputs are normalized HA registry records. No credential/config-entry data or arbitrary
entity states are returned. Manufacturer evidence identifies a runtime, never a write API.
"""

from __future__ import annotations

import math

RUNTIMES = {
    "techo5": "techo5",
    "techo5-dot": "techo5",
    "libreecho": "libreecho",
    "echomuse": "echomuse",
    "echolocal": "echolocal",
    "lanovo": "lanovo",
}
RUNTIME_VOLUME_IDS = {"libreecho": "media_player", "echomuse": "media_player"}
ROLES = {
    "speaker": ("volume", "media_player"),
    "speaker_gain": ("gain", "number"),
    "speaker_eq": ("eq", "switch"),
    "bass": ("bass", "number"),
    "treble": ("treble", "number"),
}
METADATA = (
    "min",
    "max",
    "step",
    "unit_of_measurement",
    "device_class",
    "supported_features",
)


def runtime_evidence(device):
    """Explicit manufacturer or integration-domain hints, not arbitrary name substrings.

    A manufacturer string alone is not sufficient to admit a device.  Any integration
    (e.g. ``music_assistant``) can create a device that copies a recognised manufacturer
    string from real Echo hardware.  A manufacturer match is therefore only accepted
    when the device is corroborated by its own ``integration_domains``:

    - ESPHome runtimes (``techo5``, ``techo5-dot``): require ``"esphome"`` in
      ``integration_domains``.  Music Assistant devices that copy the TECHO5 manufacturer
      string have ``integration_domains: ["music_assistant"]`` and are rejected here.
    - Ambient runtimes (``echolocal``, ``libreecho``, ``echomuse``, ``lanovo``): require
      the matching domain in ``integration_domains`` (unchanged from v0.5.8).

    Both checks prevent a device owned only by a non-Echo integration from masquerading
    as a fleet member regardless of which manufacturer string it carries.
    """
    # Runtimes whose HA integration entry uses the same name as the runtime key.
    _AMBIENT_RUNTIMES = {"echolocal", "libreecho", "echomuse", "lanovo"}
    # Runtimes that require an ESPHome config entry for corroboration.
    _ESPHOME_RUNTIMES = {"techo5", "techo5-dot"}
    evidence = []
    manufacturer = (device.get("manufacturer") or "").strip().casefold()
    integration_domains = {d.casefold() for d in device.get("integration_domains", [])}
    for project in device.get("project_names", []):
        vendor = project.partition(".")[0].casefold()
        if vendor in RUNTIMES:
            evidence.append((RUNTIMES[vendor], "esphome_project"))
    if manufacturer in RUNTIMES:
        if manufacturer in _ESPHOME_RUNTIMES:
            # ESPHome hardware brand: require the esphome integration to own the device.
            # This rejects Music Assistant clones that copy the TECHO5 manufacturer.
            if "esphome" in integration_domains:
                evidence.append((RUNTIMES[manufacturer], "manufacturer"))
        elif (
            manufacturer not in _AMBIENT_RUNTIMES or manufacturer in integration_domains
        ):
            # Ambient runtimes: require the matching domain (unchanged from v0.5.8).
            evidence.append((RUNTIMES[manufacturer], "manufacturer"))
    for domain in device.get("integration_domains", []):
        if domain in RUNTIMES:
            evidence.append((RUNTIMES[domain], "integration"))
    return evidence


def fleet_groups(devices):
    """Anchor each group at a recognized device, never an unverified hub."""
    by_id = {d["id"]: d for d in devices}
    groups = {}
    for device in devices:
        entry = device.get("config_entry_id")
        current, seen, root = device, set(), None
        while current:
            if current["id"] in seen or current.get("disabled_by"):
                root = None
                break
            seen.add(current["id"])
            if runtime_evidence(current):
                root = current["id"]
            parent = by_id.get(current.get("via_device_id"))
            if not entry or not parent or parent.get("config_entry_id") != entry:
                break
            current = parent
        if root is not None:
            groups.setdefault(root, []).append(device)
    return groups


def compose_fleet(devices, entities, states, declared, *, groups=None):
    """Gather the verified root and only its own integration's descendants."""
    by_id = {d["id"]: d for d in devices}
    if groups is None:
        groups = fleet_groups(devices)
    fleet = []
    for root_id, family in groups.items():
        root = by_id[root_id]
        # HA add-on registry entries describe controllers, not physical satellites.
        if set(root.get("integration_domains", [])) == {"hassio"}:
            continue
        if root.get("disabled_by"):
            continue
        evidence = {item for d in family for item in runtime_evidence(d)}
        if not evidence:
            continue
        candidates = {runtime for runtime, _ in evidence}
        runtime = next(iter(candidates)) if len(candidates) == 1 else "unknown"
        own = {d["id"] for d in family if not d.get("disabled_by")}
        rows = []
        for entity in entities:
            if entity.get("device_id") not in own:
                continue
            entity_id = entity["entity_id"]
            state = (
                None
                if entity.get("disabled_by") or entity.get("hidden_by")
                else states.get(entity_id)
            )
            attrs = state.get("attributes", {}) if state else {}
            metadata = {
                k: attrs[k]
                for k in METADATA
                if k in attrs and isinstance(attrs[k], (str, int, float, bool))
            }
            object_id = declared.get(entity_id)
            domain = entity_id.partition(".")[0]
            rows.append(
                {
                    "entity_id": entity_id,
                    "device_id": entity["device_id"],
                    "component": by_id[entity["device_id"]].get("name_by_user")
                    or by_id[entity["device_id"]].get("name")
                    or "Device",
                    "name": entity.get("original_name") or entity_id,
                    "domain": domain,
                    "category": entity.get("entity_category"),
                    "object_id": object_id,
                    "disabled": bool(entity.get("disabled_by")),
                    "hidden": bool(entity.get("hidden_by")),
                    "available": state is not None
                    and state.get("state") != "unavailable"
                    and (domain == "button" or state.get("state") != "unknown"),
                    "metadata": metadata,
                }
            )
        controls = {}
        for native, (role, expected_domain) in ROLES.items():
            matches = [
                e
                for e in rows
                if e["object_id"]
                == (
                    RUNTIME_VOLUME_IDS.get(runtime, native)
                    if role == "volume"
                    else native
                )
                and e["domain"] == expected_domain
                and not e["disabled"]
                and not e["hidden"]
            ]
            if len(matches) == 1 and runtime != "unknown":
                controls[role] = {
                    "entity_id": matches[0]["entity_id"],
                    "available": matches[0]["available"],
                }
                metadata = matches[0]["metadata"]
                bounds = {"gain": (0, 6), "bass": (-6, 6), "treble": (-6, 6)}
                compatible = True
                if role in bounds:
                    low, high = bounds[role]
                    compatible = (
                        metadata.get("unit_of_measurement") == "dB"
                        and metadata.get("min") == low
                        and metadata.get("max") == high
                        and metadata.get("step") == 1
                    )
                elif role == "volume":
                    flags = metadata.get("supported_features", 0)
                    compatible = isinstance(flags, int) and bool(flags & 4)
                    controls[role]["step_writable"] = bool(
                        isinstance(flags, int) and flags & 1024
                    )
                controls[role].update(
                    writable=compatible,
                    unit="%"
                    if role == "volume"
                    else ("dB" if role in bounds else None),
                )
                current = states.get(matches[0]["entity_id"], {})
                if matches[0]["available"]:
                    if role == "eq" and current.get("state") in ("on", "off"):
                        controls[role]["value"] = current["state"] == "on"
                    elif role != "eq":
                        raw = (
                            current.get("attributes", {}).get("volume_level")
                            if role == "volume"
                            else current.get("state")
                        )
                        try:
                            value = float(raw)
                            low, high = {
                                "volume": (0, 1),
                                "gain": (0, 6),
                                "bass": (-6, 6),
                                "treble": (-6, 6),
                            }[role]
                            if math.isfinite(value) and low <= value <= high:
                                controls[role]["value"] = value
                        except (TypeError, ValueError):
                            pass
        for role, control in controls.items():
            control["writable"] = bool(
                control["writable"] and control["available"] and "value" in control
            )
            if (
                role in ("bass", "treble")
                and controls.get("eq", {}).get("value") is not True
            ):
                control["writable"] = False
                control["reason"] = "Enable Speaker EQ to adjust tone."
            elif not control["writable"]:
                control["reason"] = (
                    "Unavailable state or incompatible control metadata."
                )
            if role == "volume":
                control["step_writable"] = bool(
                    control.get("step_writable") and control["writable"]
                )
        usable = [e for e in rows if not e["disabled"] and not e["hidden"]]
        fleet.append(
            {
                "id": root_id,
                "name": root.get("name_by_user") or root.get("name") or "Echo device",
                "runtime": runtime,
                "identity_evidence": sorted({source for _, source in evidence}),
                "model": root.get("model"),
                "version": root.get("sw_version"),
                "area_id": root.get("area_id"),
                "component_count": len(family) - 1,
                "components": [
                    {
                        "id": d["id"],
                        "name": d.get("name_by_user") or d.get("name") or "Component",
                        "original_name": d.get("name") or "Component",
                        "is_root": d["id"] == root_id,
                    }
                    for d in family
                    if not d.get("disabled_by")
                ],
                "available": any(e["available"] for e in usable),
                "entities": sorted(rows, key=lambda e: e["entity_id"]),
                "controls": controls,
                "additional_api": "not_configured",
                "access": "read_only",
            }
        )
    return sorted(fleet, key=lambda d: (d["name"].casefold(), d["id"]))
