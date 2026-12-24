# Echo Unified

A Home Assistant custom integration for managing compatible Echo speakers and displays from one admin-only sidebar panel.

The fleet view shows each device's Home Assistant room, with **Unassigned** for devices without an area. Speaker cards expose microphone mute, volume and assistant buttons when supported. Open a device to see its settings, actions, readings and per-user favorites.

## Install

1. Copy `custom_components/echo_unified` into the `custom_components` directory under your Home Assistant configuration directory.
2. Restart Home Assistant Core.
3. Open **Settings → Devices & services → Add integration** and select **Echo Unified**.
4. Open **Echo Unified** in the sidebar as an administrator. After an upgrade, reload the browser tab.

Use existing Home Assistant device registrations. Discovery checks integration and project metadata for TECHO5, LibreEcho, EchoLocal, EchoMuse and LANovo. Features vary by runtime and by the entities available in Home Assistant. Native setup pages retain their own permissions and admission steps.

## Echo Show 8 controls

The fleet shows Companion registrations for the two recognized Echo Show 8
models. To associate separate players and voice apps, place an optional
`echo_unified_shows.json` in the HA configuration directory. Use device
registry IDs, not entity IDs. Reload the Echo Unified entry after changing
links. For example, replace these placeholders with local IDs.

```json
{
  "companion_device_id_one": {"player": "sendspin_music_assistant_device_id_one"},
  "companion_device_id_two": {"player": "sendspin_music_assistant_device_id_two", "wake": "vaca_device_id"}
}
```

The speaker button mutes Sendspin playback only. The minus and plus buttons
step the linked player's volume. Audio buttons require compatible reported
features and an ungrouped player. The action button uses VACA Wake when
configured. Otherwise Home Assistant routes the Android Assist request
through the Companion device ID. The minimal Android app must be registered
for notifications. A successful request does not confirm microphone activation.

## Security and upgrades in 0.5.18

- The backend checks administrator status, entity permissions, current device ownership and availability for each Show command. An unavailable VACA button will never fall back to another assistant.
- Components must share their recognized parent’s configuration entry. If a card stops showing a control after an upgrade, check which integration owns that entity. Hidden and disabled entities omit readings and control metadata.
- Administrator URL overrides apply to all administrators. Use HTTPS and verify external destinations before opening them. The panel warns about external sites and unencrypted HTTP.
- Concurrent favorites saves are serialized. If two tabs replace the same device’s list, the last saved list wins.

Existing Show mappings can stay in place. Restart Home Assistant Core after replacing the integration and reload open browser tabs to load the updated controls.

Room labels come from the primary device's area. To change a label, assign an area to the device in Home Assistant. For Shows, use the Companion device. Separate camera and media player records can have their own areas.

## Development

Use Python 3.14 and a recent Node.js release. Run these commands in the repository root with a virtual environment active.

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q tests
python tests/show_bindings_check.py
npm run test:frontend
ruff check .
python tools/package.py
```

The packaging script writes a ZIP to `build/`. Keep device mappings and Home Assistant configuration outside the repository.

## Attribution

Adapted from [EchoLocal HACS](https://github.com/ygelfand/echolocal-hacs). See [NOTICE.md](NOTICE.md) and the [upstream license](EchoLocal-LICENSE). Echo Unified runs independently and does not include firmware.
