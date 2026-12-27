# Changelog

## 0.2.2

### Route planning
- Spansh now starts with an uncharged FSD and still uses neutron boosts along the route.
- Fixed an unreachable first jump from ordinary systems. On the same test ship, the first leg from Sol toward Colonia dropped from 269.23 ly to 60.92 ly.
- Fixed two other settings that Spansh was reading as enabled. Routes no longer request FSD injections or exclude secondary stars.

### DeckyHub
- DeckyHub can now match an installed copy to Livonsky/decky-neutron and check for updates.

## 0.2.1

### Navigation
- Fuel stops now show **Refuel on arrival** before the jump. Once you arrive, the reminder stays under **Current system** until you refuel or leave.
- The plugin follows the active journal even when an older log is copied into the same folder.

### Interface
- **Current system** stays visible while you edit a manual **Origin**.
- The waypoint card confirms a successful copy. If the connection drops, it dims and a **Retry** button appears.
- Waypoint selection and settings use Decky’s controller-friendly controls.

### Fixes
- Cancelling a system suggestion no longer saves an incomplete origin.
- Switching ships no longer carries over the previous ship’s fuel reading.
- Changing waypoints or disabling automatic copying cancels pending automatic clipboard requests.
- Invalid waypoint distances no longer break the panel.

## 0.2.0

### Route planning
- Added six routing algorithms and a configurable fuel reserve. The defaults are **Beam** and **0 t**.
- Startup reads recent journal entries, then tracks changes to the active file.

### Interface
- Spansh suggests system names after three characters in **Origin** and **Destination system**.
- Optional silent notifications show the next waypoint, fuel stops and arrival.
- Added **Clear route** and hid the waypoint selector after the final jump.

### Fixes
- Calculations are discarded if the origin, ship or cargo changes while plotting.
- A clipboard timeout no longer counts as a successful copy.

## 0.1.4

### Route calculation
- Fixed the **Unknown algorithm default** error when pressing **Calculate**. Spansh now receives **Beam** as the routing algorithm.

## 0.1.3

### Interface
- Renamed **Neutron Navigator** to **Decky Neutron** in Decky Loader and the plugin panel.
- Kept the existing installation folder so saved routes and settings survive the rename.

## 0.1.2

### Navigation
- Plot neutron routes with Spansh and automatically copy the next system after each jump.
- Track your current system, ship and route progress from the game journal.

### Interface and fixes
- Restored the compact panel with a tappable **Next waypoint** card.
- The neutron boost label now uses the departure system.
- Pressing Enter repeatedly no longer starts duplicate calculations.

## 0.1.1 — 2026-10-21

- Derive the neutron-boost label from the departure system.
- Clear acknowledged clipboard requests to prevent stale copies when reopening the panel.
- Add a browser fallback for manual waypoint copying and support names such as `Sagittarius A*`.
- Advance the route when the player reaches a later remaining waypoint.
- Use ship cargo counts and ignore SRV cargo updates.
- Handle full refuelling events.
- Guard concurrent route requests and report unexpected calculation and HTTP polling errors.
- Resolve the clipboard user and home directory from the runtime environment.
- Omit source maps from installation archives.
- Introduce a UI redesign, subsequently reverted in 0.1.2 following on-device feedback.

## 0.1.0 — 2026-10-20

- Initial neutron-route planner with Spansh integration.
- Journal-based location, loadout and route-progress tracking.
- Manual and automatic waypoint copying.
- Persistent route state, journal discovery and compact Decky interface.
