# Decky Neutron

**English** · [Русский](README.ru.md)

Plot neutron routes in **Elite Dangerous** with [Spansh](https://spansh.co.uk/). After each jump, Decky Neutron **automatically copies the next system to your clipboard**, even with the panel closed. Just paste it into the galaxy map.

[**Download v0.2.2 (ZIP)**](https://github.com/Livonsky/decky-neutron/releases/download/v0.2.2/DeckyNeutron-v0.2.2.zip) · [All releases](https://github.com/Livonsky/decky-neutron/releases) · [What's new](CHANGELOG.md)

## Install on Steam Deck

You’ll need SteamOS, [Decky Loader](https://decky.xyz/) and Elite Dangerous.

**DeckyHub:** Find [Decky Neutron](https://deckyhub.com/plugins/decky-neutron.html) under **Utilities**. If DeckyHub can’t verify an older installation, install the ZIP manually once. Recalculate any saved route after upgrading from 0.2.1 or earlier.

**Install from ZIP**

1. In Desktop Mode, download the ZIP above to **Downloads**. Leave it zipped.
2. Return to Gaming Mode, press **…** and open **Decky** (the plug icon).
3. Open **Settings** (the gear icon) → **General** and enable **Developer mode**.
4. Open **Developer** → **Install Plugin from ZIP File** → **Browse**.
5. Accept the third-party plugin prompt, select `DeckyNeutron-v0.2.2.zip` in **Downloads** and finish the installation.

## Fly your first route

1. Load into your ship and open **Decky Neutron**. Check **Current system** and your ship details.
2. Enter a **Destination system** and press **Calculate**. Spansh suggests systems after three characters.
3. Paste the first waypoint into the galaxy map. After each jump, paste again for the next system. To copy it manually, press the **Next waypoint** card.

The progress bar shows how many jumps are left. **Refuel on arrival** marks an upcoming stop. Once you arrive, the reminder stays beside **Current system** until you refuel or leave.

Automatic copying is on by default. Background copying needs the system clipboard service. If it’s unavailable, keep the panel open for the browser fallback.

Under **Settings & Diagnostics**, you can enable silent jump notifications or open **Advanced routing** to change the algorithm and fuel reserve.

[Guide](GUIDE.md) · [Report an issue](https://github.com/Livonsky/decky-neutron/issues) · [Contributing](CONTRIBUTING.md)

Independent community project powered by Spansh and Decky Loader. [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [FSD data sources](FSD_DATA_SOURCES.md)
