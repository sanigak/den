# Documentation protocol

Doc ID: `agent_skill`

This file records the project's supplied documentation conventions.

1. Consult relevant `docs/*.md` and `docs/schema/*.csv` before assuming behavior.
2. Keep inline comments at 15 words or fewer. Put longer explanations in docs.
3. Link code to documentation with `# DOC: doc_id#anchor` or the language equivalent.
4. Update docs and schemas in the same change when contracts, configuration,
   pipeline stages, I/O, error handling, or function signatures change.
5. Use synthetic test data and keep private configuration and evidence out of Git.

## Index

| Document | Scope |
| --- | --- |
| `configuration.md` | Environment variables, private files, local setup, sample data |
| `shopping_list.md` | Grocery entry, aisle rules, table controls, migration and offline export |
| `meal_planner.md` | Calendar windows, swaps, clearing and recipe history |
| `household_projects.md` | Projects, forms, comments, attribution, migrations |
| `workouts.md` | Fitness session planning, form guides, swaps, lift targets, logging, ownership and personal records |
| `home_control.md` | Home Control and Den Admin, roles, rules, phone check-ins, activity, delivery and preview |
| `home_overview.md`, `home_conditions.md` | Household estimates, timeline, routines and simulation |
| `home_devices.md` | Private hardware inventory, speaker channels, placement, coverage and review after moves |
| `den_bots.md` | Local Windows SwitchBot Bot discovery, registration and live status |
| `home_outputs.md`, `den_output.md` | Guided checks, manual PC output, shared Den TV and stereo chimes |
| `den_tv.md`, `den_tv_player.md` | Web channel, running order, household data and playback controls |
| `den_tv_export.md`, `den_tv_photos.md` | Private station export and bundled photo credits |
| `den_tv_scenery.md`, `den_tv_trivia.md`, `den_tv_forest_hills.md` | Field trips, quiz bank and neighborhood guide sources |
| `home_debug.md`, `pc_signals.md` | Private diagnostics and opt-in Windows readings |
| `home_lighting.md`, `home_discovery.md`, `home_playback.md` | Room targeting, Hue discovery, color scenes and temporary effects |
| `phone_arrivals.md`, `phone_ios.md`, `phone_android.md` | Per-device enrollment, setup, connection tests, reports and disconnection |
| `bridge.md`, `pair_hue.md`, `hue_morse.md` | Local Hue Bridge adapter, private setup, selection and Morse playback |
| `den_agent.md`, `door_lab.md`, `door_stream.md`, `door_eval.md` | Opt-in PC listeners, offline sound evaluation and the in-memory detector |
| `door_index.md`, `door_scan.md`, `door_review.md` | Private recording coverage, impact shortlist and offline labels |
| `room_activity.md`, `room_chart.md` | Local activity checks, temporary listener and private timelines |
| `camera_listener.md`, `camera_capture.md`, `desk_sensor.md` | Local camera setup, preview, calibration and light and desk readings |
| `home_library.md`, `home_drafts.md` | Shared content history and local routine drafts |
| `home_assistant.md`, `hue_agent.md` | Optional alternative lighting controllers |
| `fire_tv.md` | Fire OS idle screens, read-only TV relay, setup and restoration |
| `responsive_layout.md` | Device layouts, calendar day controls, browser verification |
| `security.md` | Access boundary, limits, secrets, browser and AI behavior |
| `deployment.md` | Windows installation, upgrades, backup, restore, Tailscale |
| `hardening-verification.md` | Verification scope and limits |
| `schema/*.csv` | Machine-readable data and configuration contracts |

Run the checks described in `CONTRIBUTING.md`. Update the production package
allowlist when adding application files. Record live deployment evidence privately;
public docs should describe the procedure without household identifiers.
