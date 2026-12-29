# Fitness

Doc ID: `workouts`

## Planning

Open Fitness from Home or the navigation bar. The first plan is Push.
After each saved session Den suggests the next day in the Push → Pull → Legs
cycle. Select any of the three tabs to override the suggestion. Each day
tracks its own four mixes. New mix previews the next variant without saving
anything. Finishing a session advances that day's mix, including when you
selected it manually. After mix four, the rotation returns to mix one.

| Day | Coverage | What varies |
| --- | --- | --- |
| Push | Chest, triceps and shoulder presses | Flat, incline and decline presses, fly angles, barbell, dumbbell, machine and Arnold presses, triceps dips and extensions |
| Pull | Back, biceps, rear delts and traps | Rows and pulldown grips, curls, reverse flies or face pulls, dumbbell, cable and barbell shrugs |
| Legs | Quads, glutes, hamstrings and calves | Conventional or Romanian deadlifts in every mix, squat and press variations, unilateral lifts, curls and calf raises |

The four plans per day use distinct exercise combinations. The exercise list
shows equipment and muscle emphasis. Targets stay specific to the lift and
use previous results across all session types. All planning runs locally.

Choose a duration above Start workout. New plans default to 90 minutes.
Each 30-minute step changes the exercise list, total sets and timing estimate.
Switching days, changing mixes and returning from a form guide preserve the
selected duration. Each lift has three working sets. The estimates include
setup, ramp-up and rest. Finish early or take extra time as needed.

| Minutes | Lifts | Sets | Warm-up | Opening lifts | Remaining lifts | Transitions |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | 3 | 9 | 5 min | 1 × 9 min | 2 × 7 min | 2 min |
| 60 | 5 | 15 | 6 min | 2 × 13 min | 3 × 8 min | 4 min |
| 90 | 7 | 21 | 10 min | 3 × 14 min | 4 × 8 min | 6 min |
| 120 | 9 | 27 | 10 min | 3 × 14 min | 6 × 10 min | 8 min |
| 150 | 11 | 33 | 10 min | 4 × 15 min | 7 × 10 min | 8 min |
| 180 | 13 | 39 | 12 min | 5 × 15 min | 8 × 10 min | 13 min |

Opening lifts get 150 seconds of rest and later lifts get 90 seconds.
The 30-minute plan uses 90 then 60 seconds. Swapping keeps the slot's rest.
Short mixes keep the main movements for each day, including a deadlift
variation on Legs. Longer mixes append exercises from the same split.
The original 90-minute mixes and progression rules are unchanged.

## Logging

Start workout saves the selected lifts. The set table highlights the
current row and shows previous results and upcoming targets. The reps field
shows the goal as a placeholder. Choose Log set to accept the suggested
reps or type a different count. The button shows the count with JavaScript.
For a new set a blank or omitted count uses the saved lift target, including
after a swap. Typed counts must be whole numbers from 1 to 100. Edits
require an explicit count. All sets require a weight. To override the
prescribed weight, tap its number or pencil and enter pounds in
half-pound increments. The next row returns to the prescribed weight. During
calibration enter the first weight too, then Den carries the last weight
forward. Edit opens a saved row with its actual weight and reps.

On phones Log sits between the set table and the live PR goals, including
for extra sets. Focusing weight or reps lets the logger adjust for the
[on-screen keyboard](responsive_layout.md#fitness).

Barbell weights display as lb. A pair of dumbbells uses pounds per hand
and a single dumbbell uses its own weight. Use a consistent displayed load
for the same cable or machine setup. Enter reps per side when indicated.
Why this target? shows the progression reason and previous sets when available.

The elapsed and rest timers use timestamps. The rest timer starts on save.
Skip rest and Add 30s store an override in session storage for this tab and set.
No weights, names or reps are written to browser storage by Fitness. Without
JavaScript, type the values and use the normal form buttons. Timers, live PR hints and
celebrations require JavaScript.

Expand Workout overview to choose a lift, return to a skipped lift, edit or
remove a set, or add extra sets. The list starts collapsed and keeps its
open state across in-place saves. Skip preserves completed work.
A logged set reopens a skipped lift. Completing a lift opens its summary.
Skipping with no sets advances immediately.

Keep Den connected over Tailscale. A successful write persists immediately.
If connectivity drops mid-save, keep the tab open and retry after reconnecting.
An uncertain save may already have committed. The server rejects a stale retry
and the page offers a reload. Reloading loses unsaved inputs. Opening Fitness
resumes the current session. Only empty sessions can be discarded. The gold
Finish workout button below Workout overview stays available when the list is
collapsed and shows the number of saved sets. Finishing locks those sets
and opens the recap. An unfinished session continues timing across
page closes. History shows elapsed wall time, including breaks.

## Form guides

Tap the blue underlined exercise name on the plan, set entry, edit or
exercise summary screen to see that lift's guide. Swapping exercises
updates this link. Workout overview still selects a lift for logging. Each
catalog key maps to one entry in `lift_guides.GUIDES`. Set up, One rep
and Form check describe that variation. Each guide also links to an external
example. The cable fly links label two-arm demonstrations where the Den
version trains one side at a time. Sources include the
[StrengthLog exercise directory](https://www.strengthlog.com/exercise-directory/),
[Muscle & Strength](https://www.muscleandstrength.com/exercises/),
[Crunch Fitness](https://www.youtube.com/watch?v=x4DC4b2dPHI) and
[Mayo Clinic guidance on training technique](https://www.mayoclinic.org/healthy-lifestyle/fitness/in-depth/weight-training/art-20045842).

Den renders original, simplified movement illustrations locally in Canvas.
Use the front or rear angle and side buttons to change the view without
changing the phase. A loop lasts 4.6 seconds at regular speed, or 9.2 at
half speed. Dragging the position control pauses the loop. Reduced motion
starts paused. These diagrams simplify the person and machine geometry.
Follow the equipment labels and check unfamiliar setups with a trainer.
The examples open only when selected, in a separate tab without a referrer.

With JavaScript the guide loads into the current document. The browser
history entry stores only a guide flag. The workout panel stays mounted,
preserving typed inputs and the running timers while the guide is open.
Back to workout at the top and bottom restores the original plan, set,
edit or summary and scroll position. Failed requests
leave the original screen in place. Refreshing the whole page can lose
unsaved values. Direct links and browsers without JavaScript still have
the instructions, example link and server-built return path. Guides require
a verified athlete and read no workout rows.

When adding a lift, keep its key in sync across the catalog, guide and
`lift-guide.js` pose. Inspect start, middle and end positions in both views.
Test plan, swap, edit, summary, browser history, offline retry and motion
preferences with synthetic data before deploying.

## Swaps

Swap exercise puts similar muscles first. Den ranks matches by movement
pattern, exact muscle emphasis and related groups such as upper and lower
chest. Everything else lists the remaining catalog by muscle and name,
including lifts from other days. The server requires an unused catalog key
and a slot with no logged sets. Swapping recalculates the new lift's target
and keeps the day's mix and the slot's rest period.

## Progression

Den looks through the athlete's full completed history for the latest session
with sets for each exercise. The catalog supplies its rep range and weight
increment. An exact match takes priority across all workout types.

- After more than 42 days away from that lift, Den suggests 90% of its last
  lightest weight at the bottom of the rep range.
- With no exact match, Den can use a recent variation with comparable equipment
  from `LOAD_FAMILIES`. All sets in the source's last session must reach its
  rep minimum. Den picks the most recent eligible variation within 42 days,
  names it in the logger and suggests 80% of its lightest weight at the new
  lift's minimum reps. Barbell and dumbbell loads stay separate.
- Both reductions round down to a standard increment, or to a half pound for
  very small loads. Without a usable comparison, calibrate with a comfortable
  weight and a few reps in reserve. The next set uses today's last entry.

For the same exercise within 42 days, Den uses these rules.

1. If any set falls below the range, drop one increment from the lowest load,
   bounded at zero, and reset reps to the bottom of the range.
2. For mixed weights or fewer than three sets, hold the lightest load and
   lowest rep count, capped at the upper end of the range.
3. For at least three equal-weight sets in range, aim for one rep above
   the lowest set until every set reaches the top of the range.
4. At the top, add one increment and reset reps. Hold instead if the step
   exceeds 10 percent or would exceed the log limit. Extra sets count too.

These are editable product defaults. The general approach follows the
[ACSM overview of resistance training](https://acsm.org/resistance-training-guidelines-update-2026/)
and uses a conservative ceiling informed by the
[earlier ACSM progression review](https://pubmed.ncbi.nlm.nih.gov/19204579/).
The exact rotation, rep ranges, time budget and progression rules are Den's
own heuristics. Targets are independent of estimated maximums.

## Records

Open PRs from Fitness or Personal records in History. Each athlete has
separate records for each catalog key, including sets from older workouts.
Select a lift to see its best estimated single, the set that earned it and a
table of maximum reps and first achievement dates at each exact logged weight.

- A gold star marks the first qualifying set and each strictly higher estimated
  one-rep maximum. Positive-weight singles use the logged weight. For 2–15
  reps Den uses the [Epley equation](https://www.rcplondon.ac.uk/media/j1llw4ul/pr_faqs_v51_aug_2025.pdf#page=18),
  weight × (1 + reps ÷ 30). Compare before rounding for display. Den limits the
  estimate to 15 reps. Use it to compare sets over time.
- Every weight, including zero and half-pound values, gets a rep baseline on
  first use. More reps at that weight earn a rep PR even above 15 reps.
  A set can earn both awards. Ties keep the original workout date.

The server replays completed sessions by finish time then ID, with sets in
entry order. The active logger includes today's sets and recalculates awards
after edits and removals. Changing a valid weight updates two hints.

- For a rep PR, beat the highest count at that exact weight by one. New
  weights show a baseline prompt. At 100 reps Den shows the logging limit.
- For a 1RM PR, the server calculates the minimum half-pound load strictly
  above the record for each eligible rep count. The browser finds the first
  count whose minimum is at or below the entered weight. Zero load, no
  previous estimate and no winning count within 15 reps have distinct states.

These goals include sets logged earlier in the workout and keep the prescribed
rep target unchanged. Saving a new record shows a badge and plays a short
animation. A gold star gets a ring and shimmer. Browsers supporting vibration
can give a short pulse for a rep PR and a double pulse for a gold star.
Reduced motion disables animation and vibration. Edits, failed saves and
reloads do not replay the celebration. Only finished workouts enter History. No extra record rows or badges are
persisted. The workout start date in the display time zone identifies the day.

History displays ten sessions per page, newest first. Expand a session to see
the awards earned at that time. The latest session shows next targets.
Lift progress bars show the heaviest set at up to eight recent appearances,
using the higher rep count for ties. Expand a date for all sets.

## Exercise summary

Saving the third or an extra working set opens the summary. Skipping the
remaining sets after logging at least one also opens it. The rest timer
continues. Select Next for the next incomplete lift in session order, wrapping
around as needed. Review workout appears when no incomplete lifts remain.
The Exercise complete card holds the chart and awards. Partially skipped
lifts show Sets saved instead. After the prescribed sets, a separate Extra
set card follows the summary with the same default reps, weight controls
and live PR targets. Logging another
set refreshes the chart, badges and next row for the same lift. The form
stops at eight logged sets. Edit sets opens the whole table for corrections.
For a partially skipped lift, Resume or edit sets reopens the regular table.

The chart plots the highest unrounded estimated 1RM per qualifying session
for this athlete and exercise, oldest first, up to eight points including
today. It shows the change versus the previous qualifying session. Session
details provides the dates, source sets and estimates in a table. The first
qualifying workout produces one point. With no qualifying set today Den
shows a notice and keeps any historical chart. History shows the same trend
for completed sessions only. Neither chart changes the stored workout.

## Storage

Migration 0016 updates focus choices and preserves existing rows. Full body,
Upper body and Lower body remain readable under their original labels. A
session started under an old focus retains its saved lifts and uses the
same swap rules until finished or discarded. After an old session, Den suggests
Push. Only Push, Pull and Legs are available for new sessions.

The saved lift count uniquely identifies the timing plan. Keep the mapping
from counts to minutes stable. Swaps replace a lift in place, and skipping
and extra sets leave the list length intact. Resuming uses the saved list
even when a different preview duration is in the URL. Existing seven-lift
sessions use 90 minutes. History continues to report actual elapsed time.

Migration 0015 adds `myapp_workout`. Each row contains one bounded session and
its ordered JSON lifts with targets and actual sets. Catalog keys must stay
stable for saved sessions. A partial unique constraint allows one unfinished
row per verified household display name. The existing protected device registry
determines that name on every request. Devices assigned the same name share
workouts. Reassigning an existing name exposes its history to the new holder.
Renaming starts a separate history. Use distinct names for distinct athletes.

Development without a device registry uses a single synthetic Demo athlete.
LAN and unverified clients receive connection instructions without workout
data. Scheduled backups include workout fingerprints. Prior backups without
the table compare as empty. See [the schema](schema/workouts.csv).

## Requests

Fitness generates links and success redirects under `/fitness/`. The same
views accept `/workouts/` for older bookmarks, form guides and open forms.
Both prefixes share the same session data, identity and revision checks.

| Method | Path | Behavior |
| --- | --- | --- |
| GET/HEAD | `/fitness/` | Preview by focus, 1-based mix and optional minutes, or resume using optional 1-based slot and edit |
| GET/HEAD | `/fitness/?slot=<n>&summary=1` | Show the completed or partially skipped exercise summary when sets exist and edit is absent |
| GET/HEAD | `/fitness/form/<key>/` | Show technique for an exact catalog key and an optional validated return context |
| POST | `/fitness/start/` | Start the preview with focus, mix, minutes and latest completed ID in last, or resume an existing workout |
| POST | `/fitness/<id>/` | Require current revision plus action and applicable fields from the schema |
| GET/HEAD | `/fitness/history/` | Page through finished sessions and awards |
| GET/HEAD | `/fitness/history/?records=1` | List all recorded lifts and their personal bests |
| GET/HEAD | `/fitness/history/?lift=<key>` | Show the lift's records, rep table and recent chart |

Writes use CSRF, Den's shared POST budget and SQLite IMMEDIATE transactions.
Success redirects to the current screen. Invalid fields or limits return 400,
missing verification on writes returns 403, and unknown or other athletes'
workout IDs return 404. Wrong methods return 405. A stale preview, finished
session or revision mismatch returns 409. Rate limits return 429 and database
contention returns 503. Unverified history and form guide requests redirect
to Fitness. An unknown guide key returns 404 for a verified athlete.
Invalid numeric return parameters return 400. Preview and start accept
`minutes` from 30 through 180 in steps of 30. An omitted value defaults
to 90. Unsupported durations return 400 before creating a workout.

## Verification

Run `python scripts/check.py` and `python scripts/repository_check.py`. The
workout tests cover all 72 combinations of duration, split and mix, preview
and start agreement, legacy URLs, blank rep defaults, extra sets, progression, rotation, session replay,
ranked swaps, muscle coverage, legacy sessions, input validation, ownership,
long histories, strict PR thresholds, table inputs, summaries, ties, corrections,
chart selection and legacy backup comparison. In a
separate development database, verify the phone layout, rest timer, edits,
swap, finish, reload, network interruption and the next plan. Use synthetic
data only. Keep production deployment evidence private.

## Sharing gym wins

In **Fitness > History > Sessions**, expand **Den TV** to share your recent
gym wins with other verified household screens. Sharing starts off. Screens
linked to your own athlete name can already show your wins. Sharing adds
your name, recent records, attendance and workout times to the highlights
available to other verified Den TV viewers. Your workout history stays
private. Choose **Stop sharing my wins** to withdraw those highlights from
other viewers on their next successful refresh.

Migration 0021 stores one unique display name per opt-in. Devices assigned
the same display name share this choice. Review the setting when reassigning
a device or restoring a backup. The control sends a CSRF-protected POST to
`/fitness/history/share/` with one `share` value, either `on` or `off`.
The server takes the name from the verified device. Invalid choices return
400 and unverified writes return 403. A successful write, including a repeat,
redirects to History. The usual write limits and transaction rules apply.

## Gym wins

Den TV builds [gym highlights](den_tv.md) for one authorized athlete at a
time. A workout counts after it finishes and has at least one saved set.
Its start date in the household time zone places it on a particular day,
including when the workout crosses midnight. The window covers today and
the previous six calendar dates. With no recent workouts the athlete has
no cards.

* **Strength and rep PRs** use the [record book](#records) rules. The
  player shows improvements over an existing record. A first estimate,
  a new weight's initial rep count and ties earn no card. Improving an
  earlier set in the same session can qualify. A set can earn both
  cards. For each type, the three most recent distinct lifts qualify,
  with the latest winning set per lift. Estimated one-rep maximums show
  one decimal place or two when rounding would hide an improvement.
  The detail gives the actual load and its equipment qualifier.
* **Daily streaks** require at least two consecutive training dates
  ending today or yesterday. **Weekly streaks** require at least two
  consecutive Monday–Sunday weeks including the current week. Streaks
  can extend beyond the seven-day window. Several sessions on a single
  day count as one training date.
* **Early starts** feature the earliest local start before 7 am.
  **Late sessions** feature the latest start at or after 9 pm. The
  session's set and rep totals accompany the start time.
* **Attendance** counts distinct training dates and totals sessions,
  saved sets and logged reps across the seven dates. Counts use reps as
  entered, including per-side entries.

The builder checks for a recent finish before streaming that athlete's
completed sessions in record-book order, in batches of 100. The tracker
allows up to 5,000 sessions per athlete. There is no persistent cache,
extra workout write or export of raw sets. Use `myapp.test_tv_gym` for
isolated checks.
