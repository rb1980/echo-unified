"""Domain-driven widgets and subject pages, independent of firmware model lists."""

import math

PAGES = [
    ("audio", "Audio"),
    ("microphone", "Microphone"),
    ("voice", "Voice & Wake"),
    ("lights", "Lights & Buttons"),
    ("connections", "Connections"),
    ("timers", "Timers & Alarms"),
    ("system", "System"),
    ("diagnostics", "Diagnostics"),
    ("other", "Other"),
]


def page_for(entity):
    native = entity.get("object_id") or ""
    domain = entity["domain"]
    if entity.get("category") == "diagnostic":
        return "diagnostics"
    if domain == "light" or native.startswith(
        ("ring", "segment", "button_", "mute_led", "wake_light")
    ):
        return "lights"
    if native.startswith(("microphone", "mic_", "room_", "ambient_noise", "clap_")):
        return "microphone"
    if domain == "assist_satellite" or native.startswith(
        (
            "wake",
            "assistant",
            "follow_up",
            "reply",
            "thinking",
            "max_listen",
            "max_think",
            "stop_word",
            "confirm_",
            "nearest_",
            "keep_record",
            "hangup_",
        )
    ):
        return "voice"
    if native.startswith(
        (
            "alarm",
            "timer",
            "snooze",
            "sleep_timer",
            "next_alarm",
            "next_scheduled_alarm",
        )
    ):
        return "timers"
    if native.startswith(
        (
            "bluetooth",
            "wifi",
            "network",
            "ip_address",
            "airplay",
            "spotify",
            "dlna",
            "phone",
            "intercom",
            "tailscale",
            "netbird",
            "remote_api",
            "ssh",
        )
    ):
        return "connections"
    if domain == "media_player" or native.startswith(
        (
            "speaker",
            "bass",
            "treble",
            "audio_",
            "volume_",
            "media_",
            "noise_layer",
            "voice_resampling",
            "louder_",
            "quiet_",
            "night_volume",
            "sendspin",
            "now_playing",
        )
    ):
        return "audio"
    if domain == "update" or native.startswith(
        ("firmware", "update", "restart", "setup_", "settings_", "time", "hardware_")
    ):
        return "system"
    if domain in ("sensor", "binary_sensor", "event"):
        return "diagnostics"
    return "other"


def describe(entity, state):
    """Only serialize typed setting values; arbitrary sensor/text values stay private."""
    attrs = state.get("attributes", {}) if state else {}
    value = state.get("state") if state else None
    domain = entity["domain"]
    ui = {"page": page_for(entity), "widget": "ha_dialog", "writable": False}
    if entity["disabled"] or entity["hidden"]:
        return ui
    available = entity["available"]
    if domain == "button":
        ui.update(widget="action", writable=available)
    elif domain in ("switch", "light"):
        ui.update(widget="toggle", writable=available and value in ("on", "off"))
        if value in ("on", "off"):
            ui["value"] = value == "on"
    elif domain == "number":
        low, high, step = (attrs.get(k) for k in ("min", "max", "step"))
        numeric = lambda v: type(v) in (int, float) and math.isfinite(v)
        if all(numeric(v) for v in (low, high, step)) and low <= high and step > 0:
            ui.update(
                widget="slider" if attrs.get("mode") == "slider" else "number",
                min=low,
                max=high,
                step=step,
            )
            try:
                current = float(value)
                if math.isfinite(current):
                    ui["value"] = current
                    ui["writable"] = available
            except (ValueError, TypeError):
                pass
    elif domain == "select":
        options = attrs.get("options")
        if (
            isinstance(options, list)
            and len(options) <= 256
            and all(isinstance(v, str) and len(v) <= 512 for v in options)
        ):
            ui.update(
                widget="select",
                options=options,
                writable=available and value in options,
            )
            if value in options:
                ui["value"] = value
    elif domain in ("sensor", "binary_sensor"):
        ui["widget"] = "reading"
        if domain == "binary_sensor" and value in ("on", "off"):
            ui["value"] = value == "on"
        elif domain == "sensor":
            try:
                current = float(value)
                if math.isfinite(current):
                    ui["value"] = current
            except (ValueError, TypeError):
                pass
    # HA's native dialog handles text/password inputs, actions, updates and
    # future domains. No raw string state or secret is mirrored into our payload.
    return ui


def organize(device):
    """Use actual HA subdevice membership as primary navigation when present."""
    visible = [e for e in device["entities"] if not e["hidden"] and not e["disabled"]]
    components = device.get("components", [])
    children = [c for c in components if not c["is_root"]]
    if children:
        pages = []
        for entity in device["entities"]:
            entity["ui"]["page"] = "group:" + entity["device_id"]
        root_name = next((c["original_name"] for c in components if c["is_root"]), "")
        for component in sorted(
            components, key=lambda c: (not c["is_root"], c["original_name"].casefold())
        ):
            if not any(e["device_id"] == component["id"] for e in visible):
                continue
            title = component["name"]
            if component["is_root"]:
                title = "Device"
            elif root_name and title.startswith(root_name + " "):
                title = title[len(root_name) + 1 :].capitalize()
            pages.append(
                {
                    "id": "group:" + component["id"],
                    "title": title,
                    "source": "ha_device_registry",
                }
            )
        # A player can be registered on the root while its gain/EQ live on Playback.
        # Place the enhanced audio widget alongside its actual non-volume settings.
        audio_ids = {
            c["entity_id"] for role, c in device["controls"].items() if role != "volume"
        }
        audio_group = next(
            (e["device_id"] for e in visible if e["entity_id"] in audio_ids), None
        )
        if audio_group is None:
            audio_group = next(
                (
                    c["id"]
                    for c in children
                    if c["original_name"].casefold().endswith(" playback")
                ),
                None,
            )
        if audio_group is None:
            volume = device["controls"].get("volume", {}).get("entity_id")
            audio_group = next(
                (e["device_id"] for e in visible if e["entity_id"] == volume),
                device["id"],
            )
        # TECHO5 registers this diagnostic action on the root device, but its
        # effect and purpose are specifically playback-related.
        for entity in visible:
            if entity.get("object_id") == "test_playback":
                entity["ui"]["page"] = "group:" + audio_group
        device["audio_page"] = "group:" + audio_group
        device["pages"] = pages
    else:
        device["audio_page"] = "audio"
        device["pages"] = [
            {"id": key, "title": title, "source": "fallback"}
            for key, title in PAGES
            if (key == "audio" and device["controls"])
            or any(e["ui"]["page"] == key for e in visible)
        ]
    return device
