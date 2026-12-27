# Changelog

## 0.2.2

- Fix the first jump on routes starting with an uncharged FSD. Spansh now receives numeric switches for supercharging, injections, secondary stars and refuelling.
- Include the GitHub repository in the release ZIP so DeckyHub can identify installed copies.

Recalculate routes saved before this update. If DeckyHub cannot verify the old installation, install the 0.2.2 ZIP manually once.

## 0.2.1

- Follow journal session dates and part numbers, and avoid restoring fuel from another ship.
- Keep refuelling reminders at the current system and label upcoming fuel stops separately.
- Validate saved and downloaded waypoints and cancel stale clipboard requests.
- Preserve the current system when editing a manual origin. Improve suggestion selection and cancellation.
- Show connection loss, retry and copy feedback in the compact panel. Use Decky controls for settings and waypoint selection.

## 0.2.0

- Suggest systems from Spansh for the destination and manual origin.
- Add optional silent waypoint, refuelling and arrival notifications.
- Add six routing algorithms and a separate fuel reserve under Advanced routing. Defaults are Beam and 0 t.
- Read recent journal records at startup and follow changes to the active journal.
- Reject outdated calculations after origin, ship or cargo changes. Track booster changes on new routes.
- Avoid resending unchanged routes and reporting clipboard timeouts as successful copies.
- Add Clear route in settings and hide the waypoint selector after arrival.

Routes saved by older versions may show a ship change warning until you recalculate.

## 0.1.4

- Fix the “Unknown algorithm default” error when calculating a route by using the Spansh Galaxy Plotter’s current default algorithm, `beam`.

## 0.1.3 — 2026-10-21

- Rename the plugin and its interface to Decky Neutron.
- Keep the internal installation directory to preserve settings and saved routes.
- Include the updated installation guide in the release archive.

## 0.1.2 — 2026-10-21

- Restore the compact interface used before the 0.1.1 redesign.
- Keep the routing, clipboard and journal fixes introduced in 0.1.1.
- Use the corrected neutron-boost flag in the waypoint label.
- Guard route calculation from repeated Enter-key submissions.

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
