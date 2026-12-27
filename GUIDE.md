# Decky Neutron guide

**Neutron route plotting with Spansh for Elite Dangerous, with automatic copying of the next jump destination to your clipboard.**

Plan neutron routes with Spansh, track your jumps and copy the next waypoint.

**Current version:** 0.2.2 · **Target platform:** Steam Deck / SteamOS

## Features

- Neutron routes based on your ship and engineering data.
- Automatic current-system detection and live jump progress.
- Manual and automatic next-waypoint copying.
- Route recovery after restarting the plugin.

## Requirements

- Steam Deck running SteamOS with Decky Loader installed.
- Elite Dangerous with readable journal files in its Proton prefix.
- Internet access for Spansh route calculation.

The bundled clipboard helper targets Linux x86-64. Other distributions and hardware have not been verified.

## Installation

Find [Decky Neutron in DeckyHub](https://deckyhub.com/plugins/decky-neutron.html) under **Utilities**. Versions before 0.2.2 lack the repository identifier. If DeckyHub cannot verify your installation, use the ZIP steps below once. Recalculate routes saved before 0.2.2 so Spansh starts with an uncharged FSD.

1. In Desktop Mode, download the [v0.2.2 ZIP](https://github.com/Livonsky/decky-neutron/releases/download/v0.2.2/DeckyNeutron-v0.2.2.zip) or copy a local build to your Steam Deck. Leave it as a ZIP.
2. Return to Gaming Mode, press the **…** button and open **Decky** (the plug icon).
3. Open Decky’s **Settings** (gear icon). Under **General**, enable **Developer mode**.
4. Open the **Developer** tab. Under **Install Plugin from ZIP File**, select **Browse**.
5. Accept Decky’s third-party plugin prompt, then select the ZIP in your **Downloads** folder and complete the installation.
6. Open **Decky Neutron** from the plugin list, launch Elite Dangerous and load into your ship.

Download the named plugin ZIP from the release assets, not GitHub’s **Source code** archives.

Updating from Neutron Navigator? Install this ZIP, then restart Decky Loader or your Steam Deck. Your settings and saved route stay in the same internal folder.

## Using the plugin

1. Check that **Current system** and your ship information have appeared.
2. Enter a **Destination system** and select **Calculate**. After three characters, choose a Spansh suggestion with a tap or the D-pad and **A**, or keep typing. Manual origins work the same way.
3. Press the **Next waypoint** card to copy its system name, then paste it into Elite's galaxy map.
4. Make your jump. The journal monitor updates the current system, route progress and next waypoint.

With automatic copying enabled, the next waypoint is copied after a tracked jump even when the panel is closed, provided the system clipboard provider is available. The browser fallback requires the panel to be open.

To enter a different origin, disable **Detect origin automatically** in settings. The **Origin** field appears below **Current system**. Select a suggestion with **A** or Enter. Press **B** on a suggestion or Escape to cancel. You can also type a full name and use **Calculate**.

The waypoint selector lets you choose another point in the route. Route completion is a status, not a selectable or copyable waypoint.

### Range and fuel

**Max range** displays `MaxJumpRange` from the journal's loadout. It is not a continuously calculated jump range for the ship's current fuel and cargo. Fuel is updated from supported journal events.

**Refuel on arrival** marks a future stop. Once there, the current system shows a reminder until a refuelling event or departure. If the panel loses contact with the backend, use **Retry** to request an update.

## Settings

| Setting | Purpose |
| --- | --- |
| Detect origin automatically | Use your latest journal location as the starting system. |
| Copy next waypoint automatically | Copy the next system when route progress advances. |
| Journal folder override | Use an exact journal directory instead of automatic discovery. Leave empty for automatic discovery. |
| Jump notifications | Show a silent, three-second notification after a tracked jump. Off by default. |
| Clear route | Remove the saved route and progress. |
| Advanced routing → Algorithm | Use Beam (default), Fuel, Fuel Jumps, Guided, Optimistic or Pessimistic for the next calculation. |
| Advanced routing → Fuel reserve | Leave 0 t for normal plotting. A 2 t reserve asks Spansh to exclude 2 t from fuel available for jumps. The game can still consume that fuel. |
| Retry journal discovery | Search again after changing the game installation or journal location. |

Steam library folders are read from Steam's own configuration. An additional library-path field is not needed.

Found a problem? [Open an issue](https://github.com/Livonsky/decky-neutron/issues).

## Privacy

Journal files are processed locally. System suggestions send the typed system name to Spansh after a short pause, starting at three characters. Suggestions are not saved to disk. Route requests send the origin, destination and ship parameters needed by Spansh. The plugin does not upload journal files, simulate game input or collect analytics.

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

The package command creates `build/DeckyNeutron-v0.2.2.zip`. Source maps, Python caches and development fixtures are omitted from the archive.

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
