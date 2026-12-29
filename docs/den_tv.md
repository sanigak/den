# Den TV on the web

Doc ID: `den_tv`

## Feed

Use **Den TV** in the header or **Open Den TV** on the home page. The
[web player](den_tv_player.md) and its program use Den's existing
household access rules, including the home LAN when enabled. Both accept
GET and HEAD. There is no new port, display pairing, speaker output or
routine. The desktop player's local server can stay closed.

The current player reads `/tv/library/` once and polls `/tv/program/?v=2`
on the same origin. The unversioned program preserves the original four
or five slots for existing tabs until reload. Each program response contains
the household date, zone, server time, slot length, status and display cards.
The server computes calendar dates in `DEN_DISPLAY_TIME_ZONE`.
[The schema](schema/den_tv.csv) describes the API and server functions.
Ordinary Den users see eligible stories and household summaries. The private
snapshot, scheduled copy, complete project records and administrative library
remain outside the web file set. A story link can be opened deliberately.
Bundled [photos and credits](den_tv_photos.md) and inline PNG QR codes let
the player render without calling external image services.

## Library

The read-only library contains local metadata for [field trips](den_tv_scenery.md),
[cats](den_tv_photos.md#cats), [trivia](den_tv_trivia.md) and
[Forest Hills](den_tv_forest_hills.md). The service caches the four curated
JSON files per process. It builds each guide QR locally from the same HTTPS
address as its source link. The directory includes the actual photos, which
load individually on demand. No private scheduled stories enter this library.
Repackage and restart to change bundled material. Check every asset against
`deploy/package-files.txt` and review the attribution records when adding photos.

## Running order

The web channel uses 30-second slots. Browsers use the server clock for a common rotation.
Play controls affect only the current viewer. The standalone desktop
player still has its own playback clock.

1. Show three days of meals with [illustrative photos](#dinner-photos),
   ingredients and the active shopping count. Read nine days of
   active plans so preparation instructions can precede dinner by six days.
   Skips show as Night off and empty dates as Open dinner.
2. Discovery rotates eligible local events, places and deals. If only
   professional stories or reminders qualify, they fill this slot.
3. Show a cat portrait with its credit and a short story or observation. On odd laps an eligible [gym win](#wins) takes this turn.
4. Show a Forest Hills first visit or one of the current guide bulletins.
5. Show [up to three active projects](#next-projects) on one slide.
6. Headlines carries professional stories or reminders when both desks have
   material. A single pool with multiple stories fills both slots with
   different entries, advancing by two each lap.
7. Show a trivia question for 15 seconds and its answer for 15 seconds.
8. Show a National Park Service destination with a visual clue or fact. On even laps an eligible [project win](#wins) takes this turn.

Each empty bulletin slot becomes a field trip at a different position in the
photo rotation. The eight-slot clock stays fixed even as stories come and go.
The service filters stories again on every request from their inclusive
start through the instant before expiry. It returns only display fields.
A file older than 20 minutes adds a delayed notice while expiry still
applies. A missing, oversized or invalid configured file adds an unavailable
notice and an audit warning without story text. Meals and projects still
come directly from the household database. Development and staging default
to the four core slots without a warning.

## Next projects

Each open project contributes at most one row. Pick its earliest start
or due date from today forward, using the due date if they coincide.
The local calendar has no upper cutoff. An already started project can
still appear for its upcoming deadline. Sort by date, higher urgency,
then name. If fewer than three qualify, fill spare rows from the open
backlog. Overdue deadlines come first, then other open work. Within each
group prefer higher urgency and then newer entries. Past starts and
unscheduled work have explicit labels. An empty list says so.

The feed includes each selected project's detail link, type, urgency,
assignees, dates and estimate. The open docket omits comments, descriptions and completed items. The private export still validates completion
history for compatibility. The web channel no longer uses it to build
weekly recap pages.

## Wins

The v2 program attaches optional display cards to two existing breaks.
The web player alternates them with the original breaks to keep every
screen on the same clock. An empty list leaves the original break in
place every lap. Legacy tabs ignore the additions. Reload the web player
or reopen the Fire TV channel once after upgrading. The desktop station
uses the same highlights in its own running order.

### Project wins

One project per appearance, most recent closure first. Include only
currently closed projects with a [recorded close time](household_projects.md#completion-records)
from local Monday midnight through the request instant. The project name,
description and up to three most recent comments are shortened to 90,
155 and 120 characters respectively. Whitespace is collapsed. A comment
excerpt keeps its author and rotates after a pass through all projects.
Follow the project link for the full description and thread.

The closer is the verified device owner who marked it complete. Without
that identity a separate assignment line can show up to 80 characters
of assignee names. Undated completions, planned dates, earlier comments
and snapshot observations cannot establish a closure this week. Reopening
removes the win on refresh.

### Gym wins

The request's [Fitness identity](workouts.md#storage) selects the viewer.
The cat slot can include that profile's [recent achievements](workouts.md#gym-wins)
and highlights from athletes who [enabled sharing](workouts.md#sharing-gym-wins).
The Fire relay uses the host's verified profile. Unverified and LAN requests
receive no gym wins. The server interleaves athletes' cards in order,
starting with the viewer. A malformed workout skips that athlete and
records a generic audit warning. No raw sets, private goals, device IDs
or detailed history enter the program. Neither type of win goes into the
scheduled bulletin export or static library.

## Dinner photos

Each of the three dates shows the active recipe's ingredient strings in
saved order. Preparation rules can examine another six days without
publishing those later ingredient lists. Empty dates and nights off have
no ingredients or images. Recipe edits appear with the next feed refresh.

The curated [photo catalog](den_tv_photos.md#dinners) groups local files
by dish. The first matching name pattern in `tv_program.py` selects a
group after lowercasing and converting punctuation to spaces. For a new
family, add a matching rule and a group to `tv_meal_photos.json`, include
the files in `deploy/package-files.txt`, and document source credits.
Serve all variants for scheduled meals as metadata. The player requests
only the selected image, with the first entry also exposed as `photo`
for older tabs. The meal plan, recipes and shopping list are never written
by the player.

## Publication

The existing twice-daily neighborhood editor keeps the other desks running
and searches separately for one or two verified first visits or upcoming
activities in Forest Hills, Queens. Include a practical first step, consider
visitors coming alone, and vary subject, venue and price. Check recent stories
and evergreen coverage for duplicates. Publish eligible new finds through
the station's ordinary event or place desk with area `Forest Hills` and an
ID beginning `fh-guide-`. Corrections retain existing IDs. All qualifying
guide stories rotate in the guide slot on alternate laps alongside the
evergreen bank. Preserve normal cutoff and source verification rules. The
workflow publishes only to the household channel.

The optional Windows task **Den TV - web stories** refreshes a private
snapshot from the adjacent `den-tv` project. See the
[exporter's input and validation rules](den_tv_export.md). Run these
commands from the project root in elevated Windows PowerShell on the
production host under the intended Windows account. Choose the installed
Python that has the station's Pillow and ReportLab dependencies.

```powershell
.\deploy\den-tv-feed.ps1 -Action Install -Python (Get-Command python.exe).Source
.\deploy\den-tv-feed.ps1 -Action Verify
```

Install requires the production DenHub runtime and a dedicated, ordinary
`C:\ProgramData\DenHub\tv` directory, which it creates if absent.
Only the publishing user can modify it alongside Administrators and
SYSTEM. DenHub receives read and execute access. The service reads
`program.json` without importing code from either user checkout.
A conflicting task with different arguments stops setup.

The limited interactive task uses `pythonw.exe` from the selected
installation. It runs once immediately and every five minutes while the
user is signed in. Each run has a two-minute limit and skips overlap.
Install waits up to 45 seconds for a changed snapshot timestamp and task
completion. Check the task result before retrying a slow first run.
Verify checks task state, its last result, interval, account mode and
snapshot shape, then reports the story count including upcoming stories,
file time and next run. An export failure leaves the previous file in
place. Check the last task result, both project locations, dependencies
and folder permissions before reinstalling. The protected file can be
regenerated from station data.

To disable future refreshes and stop an active run, use
`.\deploy\den-tv-feed.ps1 -Action Stop`. The last snapshot remains
available under the same time filters. Install resumes refreshes.

## Verification

Use isolated data with `myapp.test_tv` and `myapp.test_lan` plus the
synthetic exporter tests. Run `scripts/check_home_browser.py` with
Playwright Chromium and `--django-python` pointing to the Den Python
executable. It checks both home links, the eight-slot rotation, local pause,
Go live and the return link. Also exercise story variants, time sync,
expiry and reconnection in phone and wide layouts. After deployment check
that all three routes return 200, the v2 program has eight slots, warnings
are empty with a fresh export, and the next successful run advances the
file time. Keep operational reports and household data private.
