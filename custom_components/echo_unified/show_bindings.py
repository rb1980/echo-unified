"""Local device links for Show cards. Only expose verified entity IDs to admins."""

import json
import logging
from pathlib import Path


def load_links(path):
    try:
        links = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(links, dict) and all(
            isinstance(row, dict) and all(isinstance(v, str) for v in row.values())
            for row in links.values()
        ):
            return links
    except FileNotFoundError:
        return {}
    except (ValueError, OSError):
        pass
    logging.getLogger(__name__).warning("Invalid echo_unified_shows.json, controls disabled")
    return {}


def resolve_links(links, registry):
    """Require exact registry ownership, even after entity renames or reuse."""
    result = {}
    for root, row in links.items():
        targets = {}
        for role, platform, domain, key in (
            ("player", "music_assistant", "media_player", "media_player"),
            ("wake", "vaca", "button", "wake"),
            ("notify", "mobile_app", "notify", "notify"),
        ):
            owner = root if role == "notify" else row.get(role)
            if not owner or (role == "notify" and "wake" in row):
                continue
            matches = [
                e.entity_id for e in registry
                if e.device_id == owner and e.platform == platform
                and e.entity_id.startswith(domain + ".") and e.translation_key == key
                and not e.disabled_by and not e.hidden_by
            ]
            if len(matches) == 1:
                targets[role] = matches[0]
        result[root] = targets
    return result
