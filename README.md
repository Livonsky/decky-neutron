# Neutron Navigator

**Plot neutron routes. Track your jumps. Copy the next waypoint — from Steam Deck's Quick Access Menu.**

Neutron Navigator is a [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin for **Elite Dangerous**. It uses Spansh to plan routes from your ship's journal data, follows your progress as you jump, and copies the next system name for use in the galaxy map.

**Current version:** 0.1.2 · **Target platform:** Steam Deck / SteamOS · **Status:** early release

## Features

- **Ship-aware neutron routes** using journal loadout data, engineering modifiers, cargo and fuel tank capacity.
- **Automatic origin detection**, with a manual origin option.
- **Live route progress** showing completed jumps, remaining waypoints and your current system.
- **Waypoint copying** by pressing the next-waypoint card, with optional automatic copying after a jump.
- **Background journal monitoring** and clipboard support through a bundled Linux `xclip` helper.
- **Route recovery** after a plugin restart, including reconciliation with the latest journal location.
- **Route warnings** for deviations, changed ship configuration and calculation errors.

Neutron routing is always enabled. The plugin does not steer the ship, simulate key presses or paste into the game automatically.

## Requirements

- Steam Deck running SteamOS with Decky Loader installed.
- Elite Dangerous with readable journal files in its Proton prefix.
- Internet access for Spansh route calculation.

The bundled clipboard helper targets Linux x86-64. Other distributions and hardware have not been verified.

## Installation

Download `NeutronNavigator-v0.1.2.zip` from this repository's **Releases** page. GitHub's automatically generated **Source code** archives are for developers; they do not contain a built plugin.

For a manual installation:

1. Extract the release archive. It contains a directory named `NeutronNavigator`.
2. Place that directory inside `~/homebrew/plugins/` on the Steam Deck. Depending on your Decky installation, copying into this directory may require administrator access.
3. Confirm that `~/homebrew/plugins/NeutronNavigator/plugin.json` exists. Avoid a second nested `NeutronNavigator` directory.
4. Restart Decky Loader, then open **Quick Access Menu → Decky → Neutron Navigator**.
5. Launch Elite Dangerous and load into your ship so the plugin can read your location and loadout.

When updating, keep any backup **outside** `~/homebrew/plugins/`. Decky scans plugin directories and can load a backup as a duplicate plugin. A suitable backup location is `~/homebrew/plugin-backups/`.

## Using the plugin

1. Check that **Current system** and your ship information have appeared.
2. Enter a **Destination system** and select **Calculate**.
3. Press the **Next waypoint** card to copy its system name, then paste it into Elite's galaxy map.
4. Make your jump. The journal monitor updates the current system, route progress and next waypoint.

With automatic copying enabled, the next waypoint is copied after a tracked jump even when the panel is closed, provided the system clipboard provider is available. The browser fallback requires the panel to be open.

To enter a different origin, disable **Detect origin automatically** in settings. The origin input then becomes editable in the current-system area.

The waypoint selector lets you choose another point in the route. Route completion is a status, not a selectable or copyable waypoint.

### Range and fuel

**Max range** displays `MaxJumpRange` from the journal's loadout. It is not a continuously calculated jump range for the ship's current fuel and cargo. Fuel is updated from supported journal events.

## Settings

| Setting | Purpose |
| --- | --- |
| Detect origin automatically | Use your latest journal location as the starting system. |
| Copy next waypoint automatically | Copy the next system when route progress advances. |
| Journal folder override | Use an exact journal directory instead of automatic discovery. Leave empty for automatic discovery. |
| Retry journal discovery | Search again after changing the game installation or journal location. |

Steam library folders are read from Steam's own configuration. An additional library-path field is not needed.

## Troubleshooting

### Current system or ship information is missing

Load into your ship in Elite Dangerous. The plugin needs journal location and loadout events. If automatic discovery fails, set **Journal folder override** to the directory containing `Journal.*.log` files, then retry discovery.

### Copying does not work

Try pressing the waypoint card with the panel open. Background copying uses the system clipboard; the browser fallback is available while the panel is open. Restart Decky Loader after installing or updating the plugin.

### Spansh reports a certificate error

Check the Steam Deck's date and time and update SteamOS's certificate authorities. TLS certificate and hostname verification remain enabled.

### Unsupported FSD module

The plugin requires known FSD fuel constants. An unknown drive produces an explicit error instead of a guessed route. Supporting a new drive requires verified module data, not just its advertised jump range.

### A route appears outdated

Recalculate after changing ship configuration or cargo. If you jump to a later waypoint in the route, the monitor can advance to that point automatically.

## Privacy

Journal files are processed locally. Route requests send the origin, destination and ship parameters needed by Spansh. The plugin does not upload journal files, simulate game input or collect analytics.

Settings and route progress are stored in Decky's plugin settings and runtime directories. Personal journal files, local ship fixtures, credentials and build outputs are excluded from Git.

## Development

Use Node.js 22, pnpm 9 and Python 3.10 or newer. The Python backend uses the standard library; no Python packages are required for the test suite.

```sh
pnpm install --frozen-lockfile
pnpm run typecheck
python3 -m unittest discover -s tests -v
pnpm run build
pnpm run package
```

The package command creates `build/NeutronNavigator-v0.1.2.zip`. Source maps, Python caches and development fixtures are omitted from the archive.

```text
src/                    Decky frontend (React / TypeScript)
neutron_navigator/      Routing, journals, ship data and clipboard backend
main.py                 Decky backend entry point
tests/                  Backend and regression tests
scripts/                Build and packaging tools
bin/                    Bundled Linux clipboard helper
vendor/                 Clipboard helper source and license
```

The project includes automated backend tests. Gamepad focus, clipboard behavior in Gaming Mode and actual on-device layout still require hardware checks when the interface changes.

See [CONTRIBUTING.md](CONTRIBUTING.md) for development and bug-report guidance, and [CHANGELOG.md](CHANGELOG.md) for release history.

## Credits and licenses

- Route calculations are provided by Spansh.
- The plugin uses Decky Loader's API and UI libraries.
- FSD and booster data provenance is documented in [FSD_DATA_SOURCES.md](FSD_DATA_SOURCES.md), with upstream notices in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- The bundled `xclip` helper has its own [license](vendor/xclip/COPYING) and [source archive](vendor/xclip/xclip-0.13.tar.gz).

Original plugin code is covered by the [MIT license](LICENSE). Bundled dependencies and data retain their respective licenses; the MIT license does not replace those terms.

This is an independent community project and is not affiliated with Frontier Developments, Valve, Spansh or the Decky Loader team.
