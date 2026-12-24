import pytest

from custom_components.echo_unified.control import ControlError
from custom_components.echo_unified.entity_control import operation
from custom_components.echo_unified.entity_ui import describe, organize


def row(domain="number", **kw):
    return {
        "domain": domain,
        "entity_id": domain + ".new",
        "name": "New setting",
        "device_id": "root",
        "object_id": None,
        "available": True,
        "hidden": False,
        "disabled": False,
        **kw,
    }


def test_unseen_number_uses_metadata_not_firmware_mapping():
    e = row()
    e["ui"] = describe(
        e,
        {
            "state": "2.5",
            "attributes": {"min": 0, "max": 5, "step": 0.5, "mode": "slider"},
        },
    )
    assert e["ui"]["widget"] == "slider" and e["ui"]["writable"]
    assert operation(e, 3.5) == ("set_value", {"value": 3.5})
    with pytest.raises(ControlError):
        operation(e, 3.2)
    with pytest.raises(ControlError):
        operation(e, True)


def test_switch_and_select_and_unknown_domain():
    e = row("switch")
    e["ui"] = describe(e, {"state": "off"})
    assert e["ui"]["value"] is False and operation(e, True)[0] == "turn_on"
    e = row("select")
    e["ui"] = describe(e, {"state": "A", "attributes": {"options": ["A", "B"]}})
    assert operation(e, "B") == ("select_option", {"option": "B"})
    with pytest.raises(ControlError):
        operation(e, "C")
    assert describe(row("future_domain"), {"state": "private"})["widget"] == "ha_dialog"


def test_light_uses_toggle_metadata_and_service():
    e = row("light", name="LED ring")
    e["ui"] = describe(e, {"state": "off", "attributes": {"supported_color_modes": ["rgb"]}})
    assert e["ui"] == {
        "page": "lights",
        "widget": "toggle",
        "writable": True,
        "value": False,
    }
    assert operation(e, True) == ("turn_on", {})
    assert operation(e, False) == ("turn_off", {})


def test_private_strings_are_not_exported_and_disabled_never_writable():
    for domain in ("text", "sensor", "future_domain"):
        assert "SECRET" not in str(
            describe(
                row(domain), {"state": "SECRET", "attributes": {"mode": "password"}}
            )
        )
    assert not describe(row("switch", disabled=True), {"state": "on"})["writable"]
    assert not describe(
        row(), {"state": "2", "attributes": {"min": 0, "max": 5, "step": 0}}
    )["writable"]


def test_native_components_preserved_even_if_renamed_or_unknown():
    components = [
        {"id": "root", "name": "Dot", "original_name": "Dot", "is_root": True},
        {
            "id": "a1",
            "name": "First voice",
            "original_name": "Dot assistant 1",
            "is_root": False,
        },
        {
            "id": "a2",
            "name": "Dot assistant 2",
            "original_name": "Dot assistant 2",
            "is_root": False,
        },
        {
            "id": "custom",
            "name": "Brand new component",
            "original_name": "Dot strange thing",
            "is_root": False,
        },
    ]
    entities = [
        row("select", device_id="a1"),
        row("select", device_id="a2"),
        row(device_id="custom"),
    ]
    for e in entities:
        e["ui"] = describe(e, None)
    d = organize(
        {"id": "root", "components": components, "entities": entities, "controls": {}}
    )
    assert [p["title"] for p in d["pages"]] == [
        "First voice",
        "Assistant 2",
        "Brand new component",
    ]
    assert [e["ui"]["page"] for e in entities] == [
        "group:a1",
        "group:a2",
        "group:custom",
    ]


def test_flat_device_falls_back_and_playback_keeps_root_volume():
    e = row("media_player", object_id="media_player")
    e["ui"] = describe(e, None)
    d = organize(
        {
            "id": "root",
            "entities": [e],
            "controls": {"volume": {"entity_id": e["entity_id"]}},
        }
    )
    assert d["audio_page"] == "audio"
    assert d["pages"][0]["title"] == "Audio"
    gain = row("number", device_id="play", object_id="speaker_gain")
    gain["ui"] = describe(gain, None)
    d = organize(
        {
            "id": "root",
            "components": [
                {"id": "root", "is_root": True, "name": "Dot", "original_name": "Dot"},
                {
                    "id": "play",
                    "is_root": False,
                    "name": "Dot playback",
                    "original_name": "Dot playback",
                },
            ],
            "entities": [e, gain],
            "controls": {
                "gain": {"entity_id": gain["entity_id"]},
                "volume": {"entity_id": e["entity_id"]},
            },
        }
    )
    assert d["audio_page"] == "group:play"
    assert e["ui"]["page"] == "group:root"


def test_root_test_playback_action_moves_to_playback_component():
    action = row(
        "button", device_id="root", object_id="test_playback", name="Test playback"
    )
    gain = row("number", device_id="play", object_id="speaker_gain")
    for entity in (action, gain):
        entity["ui"] = describe(entity, {"state": "unknown"})
    device = organize(
        {
            "id": "root",
            "components": [
                {"id": "root", "is_root": True, "name": "Dot", "original_name": "Dot"},
                {
                    "id": "play",
                    "is_root": False,
                    "name": "Dot playback",
                    "original_name": "Dot playback",
                },
            ],
            "entities": [action, gain],
            "controls": {"gain": {"entity_id": gain["entity_id"]}},
        }
    )
    assert device["audio_page"] == "group:play"
    assert action["ui"]["page"] == "group:play"
