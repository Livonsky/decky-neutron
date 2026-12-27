# Decky Neutron

**English** · [Русский](README.ru.md)

Plot neutron routes in **Elite Dangerous** with [Spansh](https://spansh.co.uk/). After each jump, Decky Neutron **automatically copies the next system to your clipboard**, even with the panel closed. Just paste it into the galaxy map.

[**Download v0.2.2 (ZIP)**](https://github.com/Livonsky/decky-neutron/releases/download/v0.2.2/DeckyNeutron-v0.2.2.zip) · [All releases](https://github.com/Livonsky/decky-neutron/releases) · [What's new](CHANGELOG.md)

## Fly your first route

1. Load into your ship and open **Decky Neutron**. The plugin reads your location, ship, FSD and cargo from the game journal.
2. Enter a **Destination system**, for example `Colonia`. After three characters, select a suggestion with **A** or tap it. Press **B** on a suggestion to cancel.
3. Press **Calculate**. The plugin copies the first waypoint as soon as the route is ready. Automatic copying is on by default.
4. Paste the name into the galaxy map search, select the system and jump. After each jump, paste again for the next system. You can leave the Decky panel closed.

To copy a name again, press the **Next waypoint** card. If the system clipboard is unavailable, keep the panel open so the browser can handle copying.

## During a flight

| On the panel | What to do |
| --- | --- |
| **Jumps completed** / **Remaining** | Check your progress. The route and your place in it survive a restart. |
| **Neutron boost** | Supercharge your FSD in the departure system before jumping. |
| **Refuel on arrival** | Refuel at the next stop. The reminder moves to **Current system** when you arrive. |
| **Waypoints** | Pick a different target on the route. If you jump ahead to a later waypoint, progress catches up automatically. |
| **Route deviation** | The target stays the same. Return to the route or calculate a new one from your current system. |

## Settings & Diagnostics

- **Detect origin automatically** uses your current system. Turn it off to enter a different **Origin**.
- **Copy next waypoint automatically** can be switched off if you prefer to copy from the card.
- Enable **Jump notifications** for a silent three-second popup after each jump. This is off by default.
- **Advanced routing** offers six algorithms. Start with **Beam** and **0 t** of fuel reserve. A **2 t** reserve tells Spansh to plan as if the ship had two tonnes less fuel available.
- **Clear route** removes the saved route and its progress.

## Install on Steam Deck

You’ll need SteamOS, [Decky Loader](https://decky.xyz/) and Elite Dangerous.

In **DeckyHub**, find [Decky Neutron](https://deckyhub.com/plugins/decky-neutron.html) under **Utilities**. If DeckyHub can’t verify an older installation, install the ZIP manually once. Recalculate any saved route after upgrading from 0.2.1 or earlier.

**Install from ZIP**

1. In Desktop Mode, download the ZIP above to **Downloads**. Leave it zipped.
2. Return to Gaming Mode, press **…** and open **Decky** (the plug icon).
3. Open **Settings** (the gear icon) → **General** and enable **Developer mode**.
4. Open **Developer** → **Install Plugin from ZIP File** → **Browse**.
5. Accept the third-party plugin prompt, select `DeckyNeutron-v0.2.2.zip` in **Downloads** and finish the installation.

[Guide](GUIDE.md) · [Report an issue](https://github.com/Livonsky/decky-neutron/issues) · [Contributing](CONTRIBUTING.md)

Independent community project powered by Spansh and Decky Loader. [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [FSD data sources](FSD_DATA_SOURCES.md)
