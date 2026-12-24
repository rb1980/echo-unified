"""Discovery contract tests independent of a live HA instance."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "discovery",
    Path(__file__).parents[1] / "custom_components/echo_unified/discovery.py",
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
compose = module.compose_fleet


def device(id="dot", manufacturer="TECHO5", **kw):
    # Real TECHO5/ESPHome devices always carry integration_domains=["esphome"].
    # Tests that need a device without it must pass integration_domains explicitly.
    defaults = {"integration_domains": ["esphome"]} if manufacturer == "TECHO5" else {}
    defaults.update(kw)
    return {
        "id": id,
        "config_entry_id": "fixture",
        "manufacturer": manufacturer,
        "name": id,
        **defaults,
    }


def entity(id="number.renamed", device_id="playback", **kw):
    return {"entity_id": id, "device_id": device_id, "original_name": "Gain", **kw}


def test_mixed_fleet_grouping_and_renamed_entities():
    devices = [
        device(),
        device("playback", None, via_device_id="dot"),
        device("nested", None, via_device_id="playback"),
        # Non-ESPHome runtimes must carry their own integration domain so that a
        # bare manufacturer string from a foreign integration (e.g. music_assistant)
        # cannot masquerade as a fleet member.
        device("libre", "LibreEcho", integration_domains=["libreecho"]),
        device("muse", "EchoMuse", integration_domains=["echomuse"]),
        device("echo", "EchoLocal", integration_domains=["echolocal"]),
        device("other", "Unrelated"),
    ]
    rows = [entity(), entity("sensor.sample", "nested")]
    result = compose(
        devices,
        rows,
        {"number.renamed": {"state": "4", "attributes": {"min": 0, "max": 6}}},
        {"number.renamed": "speaker_gain"},
    )
    assert {d["runtime"] for d in result} == {
        "techo5",
        "libreecho",
        "echomuse",
        "echolocal",
    }
    dot = next(d for d in result if d["id"] == "dot")
    assert dot["component_count"] == 2
    assert dot["controls"]["gain"]["entity_id"] == "number.renamed"
    assert len(dot["entities"]) == 2


def test_disabled_offline_and_unrelated_states_do_not_leak():
    rows = [
        entity("text.password", "dot"),
        entity("sensor.transcript", "dot"),
        entity("number.gain", "dot", disabled_by="user"),
    ]
    states = {
        e["entity_id"]: {
            "state": "PRIVATE",
            "attributes": {"password": "SECRET", "options": ["SECRET"]},
        }
        for e in rows
    }
    result = compose([device()], rows, states, {"number.gain": "speaker_gain"})
    assert "SECRET" not in str(result) and "PRIVATE" not in str(result)
    assert result[0]["controls"] == {}
    offline = compose(
        [device()], [entity(device_id="dot")], {}, {"number.renamed": "speaker_gain"}
    )[0]
    assert not offline["available"] and not offline["controls"]["gain"]["available"]


def test_conflicting_identity_and_duplicate_entities_never_resolve_controls():
    # Two integration-domain runtimes on the same device → conflicting candidates → unknown.
    # (e.g. a device associated with both echolocal and echomuse integration entries)
    d = device("dot", "EchoLocal", integration_domains=["echolocal", "echomuse"])
    assert compose([d], [], {}, {})[0]["runtime"] == "unknown"
    # Duplicate declared entities for the same role never produce a writable control.
    rows = [entity("number.first", "dot"), entity("number.second", "dot")]
    assert (
        compose([device()], rows, {}, {e["entity_id"]: "speaker_gain" for e in rows})[
            0
        ]["controls"]
        == {}
    )


def test_cycles_and_disabled_roots_are_excluded():
    devices = [
        device("a", via_device_id="b"),
        device("b", via_device_id="a"),
        device("disabled", disabled_by="user"),
    ]
    assert compose(devices, [], {}, {}) == []


def test_names_do_not_identify_firmware_or_parse_native_roles():
    assert (
        compose([device(manufacturer="Other", name="TECHO5 EchoMuse")], [], {}, {})
        == []
    )
    assert compose([device()], [entity(device_id="dot")], {}, {})[0]["controls"] == {}


def test_runtime_volume_ids_and_writable_metadata():
    for manufacturer, native, domains in [
        ("TECHO5", "speaker", ["esphome"]),
        ("EchoLocal", "speaker", ["echolocal"]),
        ("LibreEcho", "media_player", ["libreecho"]),
        ("EchoMuse", "media_player", ["echomuse"]),
    ]:
        rows = [entity("media_player.renamed", "dot")]
        states = {
            "media_player.renamed": {
                "state": "idle",
                "attributes": {"volume_level": 0.5, "supported_features": 1028},
            }
        }
        control = compose(
            [device(manufacturer=manufacturer, integration_domains=domains)],
            rows,
            states,
            {"media_player.renamed": native},
        )[0]["controls"]["volume"]
        assert control["writable"] and control["value"] == 0.5
        assert control["step_writable"]
        states["media_player.renamed"]["attributes"]["supported_features"] = 0
        assert not compose(
            [device(manufacturer=manufacturer, integration_domains=domains)],
            rows,
            states,
            {"media_player.renamed": native},
        )[0]["controls"]["volume"]["writable"]
        states["media_player.renamed"]["attributes"]["supported_features"] = 4
        assert not compose(
            [device(manufacturer=manufacturer, integration_domains=domains)],
            rows,
            states,
            {"media_player.renamed": native},
        )[0]["controls"]["volume"]["step_writable"]


def test_tone_dependencies_and_incompatible_db_metadata():
    rows = [entity("switch.eq", "dot"), entity("number.tone", "dot")]
    declared = {"switch.eq": "speaker_eq", "number.tone": "bass"}
    states = {
        "switch.eq": {"state": "off", "attributes": {}},
        "number.tone": {
            "state": "1",
            "attributes": {"min": -6, "max": 6, "step": 1, "unit_of_measurement": "dB"},
        },
    }
    assert not compose([device()], rows, states, declared)[0]["controls"]["bass"][
        "writable"
    ]
    states["switch.eq"]["state"] = "on"
    assert compose([device()], rows, states, declared)[0]["controls"]["bass"][
        "writable"
    ]
    states["number.tone"]["attributes"]["unit_of_measurement"] = "%"
    assert not compose([device()], rows, states, declared)[0]["controls"]["bass"][
        "writable"
    ]


# ---------------------------------------------------------------------------
# Fleet de-duplication: ESPHome vs stale Music-Assistant EchoLocal devices
# ---------------------------------------------------------------------------


def test_esphome_techo5_device_is_included():
    """An ESPHome device with TECHO5 firmware appears in the fleet."""
    d = device(
        "techo5-root",
        "TECHO5",
        project_names=["TEcho5.satellite"],
        integration_domains=["esphome"],
    )
    result = compose([d], [], {}, {})
    assert len(result) == 1
    assert result[0]["runtime"] == "techo5"
    assert result[0]["id"] == "techo5-root"


def test_music_assistant_techo5_manufacturer_is_excluded():
    """A Music Assistant device with manufacturer TECHO5 (copied from an ESPHome
    device) must NOT appear in the fleet.  This is the v0.5.9 regression fix:
    techo5 manufacturer without esphome in integration_domains is rejected.

    Production evidence: MA device fixture-radar for echo-radar had manufacturer TECHO5
    but integration_domains=[music_assistant].  On v0.5.8 it bypassed the gate.
    """
    ma_radar = device(
        "ma-echo-radar",
        "TECHO5",
        integration_domains=["music_assistant"],
    )
    result = compose([ma_radar], [], {}, {})
    assert result == [], (
        "Music Assistant device with TECHO5 manufacturer must be excluded "
        "(no esphome in integration_domains)"
    )


def test_music_assistant_echolocal_manufacturer_is_excluded():
    """A Music Assistant device whose manufacturer is EchoLocal (stale label from
    before a reflash) must NOT appear in the fleet.  It has no echolocal config entry.
    This is the production bug that caused phantom Dot1-4 cards.
    """
    ma_device = device(
        "ma-dot1",
        "EchoLocal",
        integration_domains=["music_assistant"],
    )
    result = compose([ma_device], [], {}, {})
    assert result == [], (
        "Music Assistant device with stale EchoLocal manufacturer should be excluded"
    )


def test_genuine_echolocal_integration_device_is_included():
    """A device that actually belongs to the echolocal HA integration must still
    appear in the fleet — the domain gate must not block legitimate members.
    """
    d = device(
        "echolocal-real",
        "EchoLocal",
        integration_domains=["echolocal"],
    )
    result = compose([d], [], {}, {})
    assert len(result) == 1
    assert result[0]["runtime"] == "echolocal"


def test_duplicate_esphome_and_music_assistant_devices_collapse_to_esphome():
    """When an ESPHome TECHO5 device and a Music Assistant EchoLocal device both exist
    for the same physical unit, only the ESPHome device should appear in the fleet.
    The Music Assistant copy (stale manufacturer) must be filtered out entirely.
    """
    esphome_dev = device(
        "esphome-dot1",
        "TECHO5",
        project_names=["TEcho5.satellite"],
        integration_domains=["esphome"],
    )
    ma_copy = device(
        "ma-dot1",
        "EchoLocal",
        integration_domains=["music_assistant"],
    )
    result = compose([esphome_dev, ma_copy], [], {}, {})
    assert len(result) == 1, (
        f"Expected 1 fleet entry (ESPHome only), got {len(result)}: "
        f"{[d['id'] for d in result]}"
    )
    assert result[0]["id"] == "esphome-dot1"
    assert result[0]["runtime"] == "techo5"


# ---------------------------------------------------------------------------
# Regression test: synthetic fleet payload (v0.5.9)
# 4 TECHO5 Dots + 1 TECHO5 Radar, each with a Music Assistant phantom companion.
# Expected output: exactly 5 fleet cards (one per physical device, all techo5).
# ---------------------------------------------------------------------------


def _make_esphome_device(device_id, name, model, sw_version, mac):
    """Mirror of a live ESPHome TECHO5 device as seen in the HA device registry."""
    return {
        "id": device_id,
        "name": name,
        "manufacturer": "TECHO5",
        "model": model,
        "sw_version": sw_version,
        "integration_domains": ["esphome"],
        "connections": [["mac", mac]],
        "identifiers": [],
        "via_device_id": None,
    }


def _make_ma_device(device_id, name, model, manufacturer, ma_player_id):
    """Mirror of a Music Assistant player device as seen in the HA device registry."""
    return {
        "id": device_id,
        "name": name,
        "manufacturer": manufacturer,
        "model": model,
        "sw_version": None,
        "integration_domains": ["music_assistant"],
        "connections": [],
        "identifiers": [["music_assistant", ma_player_id]],
        "via_device_id": None,
    }


def _make_ma_entities(device_id, player_id, media_player_entity_id, button_entity_id):
    """The 2 entities that Music Assistant creates per player device."""
    return [
        {
            "entity_id": media_player_entity_id,
            "device_id": device_id,
            "original_name": media_player_entity_id.split(".")[-1]
            .replace("_", " ")
            .title(),
            "platform": "music_assistant",
        },
        {
            "entity_id": button_entity_id,
            "device_id": device_id,
            "original_name": "Favorite Current Song",
            "platform": "music_assistant",
        },
    ]


SAMPLE_ESPHOME_DEVICES = [
    _make_esphome_device(
        "fixture-device-8",
        "dot1",
        "Echo Dot 2 (biscuit)",
        "v1.0.61 (ESPHome 2026.5.1)",
        "02:00:00:00:00:03",
    ),
    _make_esphome_device(
        "fixture-device-5",
        "dot2",
        "Echo Dot 2 (biscuit)",
        "v1.0.61 (ESPHome 2026.5.1)",
        "02:00:00:00:00:02",
    ),
    _make_esphome_device(
        "fixture-device-4",
        "dot3",
        "Echo Dot 2 (biscuit)",
        "v1.0.61 (ESPHome 2026.5.1)",
        "02:00:00:00:00:04",
    ),
    _make_esphome_device(
        "fixture-device-3",
        "dot4",
        "Echo Dot 2 (biscuit)",
        "v1.0.61 (ESPHome 2026.5.1)",
        "02:00:00:00:00:01",
    ),
    _make_esphome_device(
        "fixture-device-9",
        "echo-radar",
        "Echo 2nd gen (radar)",
        "v1.0.53-livekit.radar (ESPHome 2026.5.1)",
        "02:00:00:00:00:05",
    ),
]

SAMPLE_MA_PHANTOM_DEVICES = [
    _make_ma_device(
        "fixture-device-1",
        "dot1",
        "Echo Dot 2 (biscuit)",
        "EchoLocal",  # stale manufacturer: dots were reflashed to TECHO5 after MA registered them
        "fixture-player-2",
    ),
    _make_ma_device(
        "fixture-device-2",
        "dot2",
        "Echo Dot 2 (biscuit)",
        "EchoLocal",
        "fixture-player-5",
    ),
    _make_ma_device(
        "fixture-device-6",
        "dot3",
        "Echo Dot 2 (biscuit)",
        "EchoLocal",
        "fixture-player-4",
    ),
    _make_ma_device(
        "fixture-device-10",
        "dot4",
        "Echo Dot 2 (biscuit)",
        "EchoLocal",
        "fixture-player-1",
    ),
    _make_ma_device(
        "fixture-device-7",
        "echo-radar",
        "Echo 2nd gen (radar)",
        "TECHO5",  # MA copied TECHO5 manufacturer — bypassed v0.5.8 gate
        "fixture-player-3",
    ),
]

SAMPLE_MA_ENTITIES = (
    _make_ma_entities(
        "fixture-device-1",
        "fixture-player-2",
        "media_player.dot1",
        "button.dot1_favorite_current_song",
    )
    + _make_ma_entities(
        "fixture-device-2",
        "fixture-player-5",
        "media_player.dot2",
        "button.dot2_favorite_current_song",
    )
    + _make_ma_entities(
        "fixture-device-6",
        "fixture-player-4",
        "media_player.hush_one",
        "button.hush_one_favorite_current_song",
    )
    + _make_ma_entities(
        "fixture-device-10",
        "fixture-player-1",
        "media_player.hush_two",
        "button.hush_two_favorite_current_song",
    )
    + _make_ma_entities(
        "fixture-device-7",
        "fixture-player-3",
        "media_player.echo_radar",
        "button.echo_radar_favorite_current_song",
    )
)

SAMPLE_MA_STATES = {
    "media_player.dot1": {
        "state": "idle",
        "attributes": {"volume_level": 0.6, "mass_player_type": "speaker"},
    },
    "media_player.dot2": {"state": "idle", "attributes": {"volume_level": 0.6}},
    "media_player.hush_one": {"state": "idle", "attributes": {"volume_level": 0.6}},
    "media_player.hush_two": {"state": "idle", "attributes": {"volume_level": 0.6}},
    "media_player.echo_radar": {"state": "idle", "attributes": {"volume_level": 0.3}},
}


def test_synthetic_fleet_fixture_yields_exactly_5_cards():
    """Synthetic registry fixture: 5 ESPHome TECHO5 devices + 5 Music Assistant
    phantom companions → compose_fleet must return exactly 5 cards.

    Before v0.5.9: 10 cards (5 real + 5 MA phantoms incl. echo-radar with TECHO5 mfr).
    After v0.5.9:   5 cards (ESPHome devices only; MA devices excluded by domain gate).

    """
    all_devices = SAMPLE_ESPHOME_DEVICES + SAMPLE_MA_PHANTOM_DEVICES
    all_entities = SAMPLE_MA_ENTITIES  # ESPHome devices have no entities in fixture
    result = compose(all_devices, all_entities, SAMPLE_MA_STATES, {})

    assert len(result) == 5, (
        f"Expected exactly 5 fleet cards (one per physical device), "
        f"got {len(result)}: {[(d['id'], d['runtime']) for d in result]}"
    )

    # All 5 cards must be the ESPHome TECHO5 devices, not the MA phantom copies.
    result_ids = {d["id"] for d in result}
    expected_ids = {d["id"] for d in SAMPLE_ESPHOME_DEVICES}
    phantom_ids = {d["id"] for d in SAMPLE_MA_PHANTOM_DEVICES}

    assert result_ids == expected_ids, (
        f"Fleet contains wrong device IDs.\n"
        f"  Expected: {sorted(expected_ids)}\n"
        f"  Got:      {sorted(result_ids)}\n"
        f"  Phantoms in result: {sorted(result_ids & phantom_ids)}"
    )

    # All 5 must have runtime=techo5.
    runtimes = {d["runtime"] for d in result}
    assert runtimes == {"techo5"}, f"Expected all techo5 runtimes, got: {runtimes}"

    # Verify no phantom MA device IDs leaked into the fleet.
    for card in result:
        assert card["id"] not in phantom_ids, (
            f"Phantom MA device {card['id']!r} appeared in the fleet"
        )


def test_music_assistant_techo5_radar_phantom_excluded_in_isolation():
    """The specific v0.5.9 regression: a standalone Music Assistant device with
    manufacturer TECHO5 (the echo-radar phantom, device fixture-radar) must be excluded
    even when no ESPHome device is present in the registry.

    On v0.5.8 this device appeared as a 10th fleet card because techo5 was not in
    _AMBIENT_RUNTIMES and the manufacturer match was unconditional.
    """
    ma_radar = _make_ma_device(
        "fixture-device-7",
        "echo-radar",
        "Echo 2nd gen (radar)",
        "TECHO5",
        "fixture-player-3",
    )
    result = compose([ma_radar], [], {}, {})
    assert result == [], (
        "Music Assistant echo-radar device (manufacturer=TECHO5, "
        "integration_domains=[music_assistant]) must be excluded from the fleet"
    )


def test_shared_hub_cannot_promote_parent_or_other_devices():
    devices = [
        device("bridge", None),
        device("dot", via_device_id="bridge"),
        device("playback", None, via_device_id="dot"),
        device("sibling", None, via_device_id="bridge"),
        device("foreign", None, via_device_id="dot", config_entry_id="other"),
        device("orphan", None, via_device_id="foreign"),
        device("second", via_device_id="bridge", config_entry_id="other"),
    ]
    rows = [entity("switch." + d["id"], d["id"]) for d in devices]
    result = compose(devices, rows, {}, {})
    assert {d["id"]: {r["device_id"] for r in d["entities"]} for d in result} == {
        "dot": {"dot", "playback"},
        "second": {"second"},
    }


def test_missing_entry_id_does_not_prove_shared_ownership():
    result = compose(
        [
            device(config_entry_id=None),
            device("child", None, via_device_id="dot", config_entry_id=None),
        ],
        [entity(device_id="child")],
        {},
        {},
    )
    assert result[0]["component_count"] == 0
    assert result[0]["entities"] == []
