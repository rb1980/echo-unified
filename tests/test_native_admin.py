"""Native navigation must not imply OS knowledge, reachability or authorization."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.exceptions import Unauthorized
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.echo_unified.discovery import compose_fleet
from custom_components.echo_unified.native_admin import (
    describe_admin,
    host_url,
    safe_url,
)
from custom_components.echo_unified.websocket import ws_set_admin_url


def admin(runtime="techo5", root=None, connections=None, entities=None):
    return describe_admin(
        {"runtime": runtime, "entities": entities or []},
        root or {},
        connections if connections is not None else [{"host": "192.0.2.5"}],
    )


def test_runtime_defaults_target_correct_endpoint_and_do_not_infer_os():
    expected = {
        "techo5": "http://192.0.2.5:8181/setup",
        "libreecho": "http://192.0.2.5:8080/",
    }
    for runtime, url in expected.items():
        result = admin(runtime)
        assert result["url"] == url
        assert result["url_source"] == "runtime_default"
        assert result["os"] is None
        assert result["reachability"] == "not_checked"
    assert "controller" in admin("echomuse")["hint"]
    assert admin("echomuse")["url"] is None
    assert admin("echolocal")["url"] is None
    assert "does not imply a web server" in admin("echolocal")["hint"]
    assert admin("unknown")["url"] is None
    assert admin(connections=[{}, {}])["url"] is None


def test_reported_configuration_url_and_advertised_port_win():
    assert (
        admin(root={"configuration_url": "https://device.example:9443/admin"})["url"]
        == "https://device.example:9443/admin"
    )
    assert (
        admin(connections=[{"host": "192.0.2.7", "webserver_port": 9000}])["url"]
        == "http://192.0.2.7:9000/setup"
    )
    assert (
        admin("echolocal", root={"configuration_url": "http://192.0.2.5:443"})["url"]
        == "https://192.0.2.5:443"
    )
    assert (
        admin(
            "echomuse",
            root={"configuration_url": "homeassistant://app/example_controller"},
        )["url"]
        == "/hassio/ingress/example_controller"
    )
    assert host_url("2001:db8::1", "http", 8080) == "http://[2001:db8::1]:8080/"


@pytest.mark.parametrize(
    "value",
    [
        "javascript:alert(1)",
        "//bad.example/",
        "https://user:secret@device/",
        "https://device/?token=secret",
        "https://device/#secret",
        "https://device:99999",
        "https://device\\@bad/",
        "https://device/\n",
        "homeassistant://app/../../evil",
    ],
)
def test_unsafe_links_rejected(value):
    assert safe_url(value) is None
    assert host_url(value, "http", 8080) is None


def test_setup_control_requires_unique_declared_switch_and_preserves_gate():
    row = {
        "object_id": "setup_page",
        "entity_id": "switch.renamed",
        "domain": "switch",
        "hidden": False,
        "disabled": False,
        "ui": {"value": False, "writable": True},
    }
    result = admin(entities=[row])
    assert result["setup"] == {
        "entity_id": "switch.renamed",
        "open": False,
        "writable": True,
    }
    assert "does not admit a browser" in result["hint"]
    assert admin(entities=[row, row])["setup"] is None
    assert admin(entities=[{**row, "disabled": True}])["setup"] is None
    assert admin("libreecho", entities=[row])["setup"] is None


def test_project_evidence_detects_and_conflicts_without_name_guessing():
    root = {
        "id": "root",
        "name": "EchoMuse emOS",
        "project_names": ["LibreEcho.satellite"],
    }
    assert compose_fleet([root], [], {}, {})[0]["runtime"] == "libreecho"
    # A device with both a LibreEcho project_name AND a TECHO5 manufacturer (which
    # requires esphome in integration_domains to fire) produces conflicting evidence.
    root["manufacturer"] = "TECHO5"
    root["integration_domains"] = ["esphome"]
    assert compose_fleet([root], [], {}, {})[0]["runtime"] == "unknown"


async def test_admin_url_override_persists_and_reset_restores_detection(hass):
    entry = MockConfigEntry(domain="echo_unified")
    entry.add_to_hass(hass)
    hass.data["echo_unified"] = {"active": True}
    connection = MagicMock(user=SimpleNamespace(is_admin=True))
    with patch(
        "custom_components.echo_unified.websocket.snapshot",
        return_value={"devices": [{"id": "dot"}]},
    ):
        ws_set_admin_url(
            hass,
            connection,
            {
                "id": 1,
                "device_id": "dot",
                "url": "https://controller.example/hassio/ingress/controller",
            },
        )
        assert (
            entry.options["admin_urls"]["dot"]
            == "https://controller.example/hassio/ingress/controller"
        )
        ws_set_admin_url(hass, connection, {"id": 2, "device_id": "dot", "url": ""})
        assert entry.options["admin_urls"] == {}
        ws_set_admin_url(
            hass,
            connection,
            {"id": 3, "device_id": "dot", "url": "https://user:secret@device/"},
        )
        connection.send_error.assert_called_with(
            3,
            "invalid_url",
            "Use an HTTP or HTTPS URL without credentials, query parameters or fragments",
        )
        ws_set_admin_url(
            hass, connection, {"id": 4, "device_id": "other", "url": "https://device/"}
        )
        assert connection.send_error.call_args.args[1] == "unsupported"
        connection.user.is_admin = False
        with pytest.raises(Unauthorized):
            ws_set_admin_url(
                hass,
                connection,
                {"id": 5, "device_id": "dot", "url": "https://device/"},
            )


def test_controller_app_is_not_a_satellite_and_current_ha_app_url_is_supported():
    assert (
        safe_url("homeassistant://config/app/acc06409_controller")
        == "/hassio/ingress/acc06409_controller"
    )
    root = {
        "id": "controller",
        "manufacturer": "EchoMuse",
        "integration_domains": ["hassio"],
    }
    assert compose_fleet([root], [], {}, {}) == []


@pytest.mark.parametrize(
    "char", ["\u202e", "\u2066", "\u200b", "\x7f", "\x85", "\u00a0", "\u2028"]
)
def test_reject_invisible_admin_url_characters(char):
    assert safe_url(f"https://example.org/a{char}b") is None
    assert safe_url(f"https://a{char}b.example/") is None
