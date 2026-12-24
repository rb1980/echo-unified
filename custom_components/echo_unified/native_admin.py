"""Native admin links from declared metadata; never probe or admit a browser."""

import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit

LABELS = {
    "techo5": "TECHO5",
    "echolocal": "EchoLocal",
    "libreecho": "LibreEcho",
    "echomuse": "EchoMuse",
    "lanovo": "LANovo",
}


def safe_url(value):
    """Allow credential-free web links and HA's declared add-on shortcut only."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    if (
        any(c.isspace() or unicodedata.category(c).startswith("C") for c in value)
        or "\\" in value
    ):
        return None
    if value.startswith(("homeassistant://app/", "homeassistant://config/app/")):
        slug = value.split("/app/", 1)[1]
        return (
            f"/hassio/ingress/{slug}" if re.fullmatch(r"[a-zA-Z0-9_-]+", slug) else None
        )
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.port == 0
            or "%" in parsed.netloc
        ):
            return None
        return urlunsplit(parsed)
    except ValueError:
        return None


def host_url(host, scheme, port):
    if not isinstance(host, str) or not host:
        return None
    try:
        address = ipaddress.ip_address(host)
        host = f"[{address}]" if address.version == 6 else str(address)
    except ValueError:
        if len(host) > 253 or not re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host
        ):
            return None
    return safe_url(f"{scheme}://{host}:{port}/")


def describe_admin(device, root, connections):
    runtime = device["runtime"]
    info = connections[0] if len(connections) == 1 else {}
    result = {
        "implementation": LABELS.get(runtime, "Unknown implementation"),
        "reported_software": root.get("sw_version"),
        "project": info.get("project_name") or None,
        "project_version": info.get("project_version") or None,
        "api_version": info.get("esphome_version") or None,
        "os": None,
        "url": None,
        "url_source": None,
        "reachability": "not_checked",
        "setup": None,
    }
    if runtime == "unknown":
        result["hint"] = (
            "Conflicting implementation metadata. Native admin compatibility is unknown."
        )
        return result
    url = safe_url(root.get("configuration_url"))
    source = "ha_configuration_url" if url else None
    if not url:
        port = info.get("webserver_port")
        if type(port) is int and 0 < port <= 65535:
            scheme = "https" if runtime == "echolocal" and port == 443 else "http"
            url = host_url(info.get("host"), scheme, port)
            source = "esphome_advertised" if url else None
    if not url and runtime in ("techo5", "libreecho"):
        scheme, port = {
            "techo5": ("http", 8181),
            "libreecho": ("http", 8080),
        }[runtime]
        url = host_url(info.get("host"), scheme, port)
        source = "runtime_default" if url else None
    if url and runtime == "techo5":
        parsed = urlsplit(url)
        if parsed.scheme in ("http", "https") and parsed.path in ("", "/"):
            url = urlunsplit(parsed._replace(path="/setup"))
    # HA generates http links for every advertised port, even HTTPS-only servers.
    if url and runtime == "echolocal":
        parsed = urlsplit(url)
        if parsed.scheme == "http" and parsed.port == 443:
            url = urlunsplit(parsed._replace(scheme="https"))
    result.update(url=url, url_source=source)
    if runtime == "techo5":
        matches = [
            e
            for e in device["entities"]
            if e["object_id"] == "setup_page"
            and e["domain"] == "switch"
            and not e["hidden"]
            and not e["disabled"]
        ]
        if len(matches) == 1:
            entity = matches[0]
            result["setup"] = {
                "entity_id": entity["entity_id"],
                "open": entity["ui"].get("value"),
                "writable": entity["ui"].get("writable", False),
            }
        result["hint"] = (
            "Open the setup listener, then open its page and follow the device’s approval instructions. On a Dot, press the action button when asked; screen devices may ask you to Allow access or enter a PIN. Opening the listener does not admit a browser. Setup closes automatically after inactivity."
        )
    elif runtime == "echomuse":
        result["hint"] = (
            "Use the existing EchoMuse controller dashboard. HA add-on installations may require HA ingress; an ESPHome connection does not establish its web address. Set the existing dashboard URL below if none is advertised. A new-controller certificate migration notice does not by itself mean this device has a trust failure. Its ESPHome project version is not necessarily the device firmware or emOS version."
        )
    elif runtime == "echolocal" and not url:
        result["hint"] = (
            "No native web admin interface is advertised by this device. EchoLocal-compatible ESPHome support does not imply a web server; use the controls in this panel or configure a known admin URL below."
        )
    else:
        result["hint"] = (
            "Opens the implementation’s own admin interface. Its authentication remains in that interface."
        )
    return result
