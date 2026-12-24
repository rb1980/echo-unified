"""Run directly with python3. Uses synthetic registry entries only."""
import runpy
from pathlib import Path
from types import SimpleNamespace

resolve = runpy.run_path(str(Path(__file__).parents[1] / "custom_components/echo_unified/show_bindings.py"))["resolve_links"]
links = {"one": {"player": "p1"}, "two": {"player": "p2", "wake": "v2"}}


def item(owner, platform, entity_id, key):
    return SimpleNamespace(device_id=owner, platform=platform, entity_id=entity_id,
                           translation_key=key, hidden_by=None, disabled_by=None)


rows = [
    item("p1", "music_assistant", "media_player.one", "media_player"),
    item("p2", "music_assistant", "media_player.two", "media_player"),
    item("one", "mobile_app", "notify.one", "notify"),
    item("two", "mobile_app", "notify.stale", "notify"),
    item("v2", "vaca", "button.two", "wake"),
    item("v2", "vaca", "button.other", "interrupt"),
]
assert resolve(links, rows) == {
    "one": {"player": "media_player.one", "notify": "notify.one"},
    "two": {"player": "media_player.two", "wake": "button.two"},
}
rows[0].disabled_by = "user"
rows[4].hidden_by = "user"
rows.append(item("p2", "music_assistant", "media_player.extra", "media_player"))
assert resolve(links, rows) == {"one": {"notify": "notify.one"}, "two": {}}
