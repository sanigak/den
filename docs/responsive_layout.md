# Responsive layout

Doc ID: `responsive_layout`

## Shared layout

The viewport follows the device width and leaves browser zoom enabled. Main
content uses Bootstrap's container breakpoints and matching 15px grid gutters,
with safe-area padding for screen cutouts. Long text wraps within cards and
flex children. Page-wide horizontal clipping must not conceal overflow defects.

Navigation is sticky and participates in document layout, including when its
mobile menu expands. Below 992px it can scroll within the viewport on short
landscape screens. Starting at 992px the eight links share a row at standard
text size. The links have narrower side padding through 1199px and can move
to a new row as text grows. The footer follows the content, with flex layout
placing it at the bottom of short pages. It never covers form actions. There is one main
landmark, supplied by the base template.

**Den TV** opens `/tv/` from the main navigation and a full-width home
shortcut between the welcome message and the first pair of cards. The whole
shortcut is one link with a minimum 44px tap target. Both links also appear
on the home LAN. The shortcut requires no listener or admin permissions.

Fields have automatic height and a minimum height of 44px, allowing their text
and padding to fit. Touch and narrow-screen fields retain a 1rem font size.
Buttons, form actions, and modal footers wrap. Touch and narrow-screen buttons
have a minimum height of 44px. Modals scroll vertically and retain close, Escape,
focus trapping, restoration, and background inertness from `ui.js`. Selects use
a consistent CSS arrow and ellipsis so WebKit's native control cannot create
horizontal overflow from long option names; the native choice menu still works.

`DenModal.open(element, trigger = document.activeElement)` accepts the initiating
control explicitly. Click handlers provide it because some browsers do not focus
clicked buttons. Closing the modal restores focus to that control; automatic
open callers retain the existing default.

## Calendar

The month has five rows and seven equal columns using `repeat(7, minmax(0, 1fr))`.
Muted cells show real adjacent dates. A six-week month includes a control for
the omitted dates. The legend and day dialog identify meal types and overrides.
Cells and meal badges can shrink; long recipe names use ellipses within the cell.
Day numbers and weekday headings remain visible. Below 401px, the month heading
has its own navigation row. Top actions wrap when they cannot fit side by side.

Every populated date has a native `.day-open` button. Clicking, tapping, Enter,
or Space opens the existing meal modal with the full planned name, including
skip and empty-plan descriptions. Past dates display information only. Today
and future dates offer Overwrite, Swap with another planned meal and Skip day as applicable.
Desktop hover shortcuts remain available; below 992px or on touch/no-hover
devices those small shortcuts are hidden in favor of opening the full day.

`openSwapModal(cell, trigger)` reads the date, recipe ID, and editability from the selected
calendar cell. It resets the picker and all modal controls on each opening,
copies the meal name with `textContent`, and disables hidden write controls for
past dates. Selecting an unassigned/skip date resets the recipe picker to its
first option instead of carrying a previous day's selection forward.

Clear Meals opens a dialog on both the calendar and the empty-recipe screen.
The two date pickers stack on phones. The future and all-date shortcuts work
independently of the selected range. See [Clear meals](meal_planner.md#clear-meals).

## Fitness

[Fitness](workouts.md) offers Push, Pull and Legs tabs with a muscle summary
for the current plan. Six duration links above Start workout select 30 to
180 minutes, with 90 highlighted by default. Below 375px they wrap into
two rows of three. Check the selected link, lift count and estimated timing
after switching days or mixes and returning from a guide. The active banner
shows planned minutes separately from the elapsed timer.
Fitness stacks the plan and active exercise above the lift list
below 992px. A shaded header and grid lines align set, weight in pounds,
reps and status across every row. The highlighted row has an editable weight
with a pencil and an outlined reps field. Both inputs and saved set Edit
links retain 44px tap targets. Log shows the effective count, including the
default for a blank field. Live PR goals sit side by side. Below 992px
the Log button appears immediately above the goals.
When either field gains focus or the visual viewport
resizes, the logger checks the available height after the keyboard settles.
It scrolls just enough to clear the Log or Save button and allows extra space
for an overlaid keyboard toolbar. If the collapsed list leaves too little
scroll space, the workout panel temporarily adds the missing height below
its controls. The padding clears when the keyboard closes. Scrolling stops
before the field reaches the sticky navigation. Manual scrolling remains
available.

Test a first weight, a later set, a correction and an extra set with a shortened
viewport. Check that both the field and action fit, the button accepts a tap
and entering a weight reveals goals without moving the button.

Exercise complete, Extra set and Workout overview have separate cards with
matching headings. The optional Extra set card comes before Workout overview
in the right column, or below the summary on narrow screens. Workout overview
uses a native disclosure with the lift count and a chevron. It starts closed
and retains its state across in-place saves. Check both touch and keyboard
activation. Finish workout stays below the disclosure whether open or closed.
Empty workouts offer Discard in the same spot. A set save refreshes the active
panel and returns focus to the exercise heading. Reduced motion disables
celebrations and vibration. Test the table, badges, history tabs, rest timer,
SVG performance chart, session details and manual Next link at each width.
Blue underlined exercise names on the plan, set and summary open form guides.
Back to workout appears at both ends of the guide. Form guides place the
illustration beside the instructions on wide screens.
At 820px and below, both stack with the animation controls first. Check both
angles, manual scrubbing, reduced motion and returning to unsubmitted inputs.

## Home Control

[Household controls](home_control.md) have two scene columns on phones,
four on desktop, and room panels stack below 768px. The brightness slider
has separate Off and Set actions. Each scene button includes a text label.
Admin uses wrapping links and native disclosures for lights and enrollment.
Schedule editing hides irrelevant fields when JavaScript is available.
All ordinary submissions and administration checks work without JavaScript.
See the [optional Chromium check](home_control.md#verification).

## Other screens

Home cards retain two columns on phones, with complete descriptions and wrapping
buttons. Mascot animation respects reduced-motion preferences. The shopping action
row starts with Clear List, followed by both Smart Export buttons on desktop and phones.
A short note explains that the printable PDF groups items by aisle. The item, category,
and timestamp columns share Projects sort and filter menus. The shopping table
scrolls within its own focusable region and wraps long item names. Recipe forms wrap their
actions; recipe names and ingredients wrap even without spaces.

Recipes have a scrollable table and a responsive card grid. Switching layout
retains the sorter, filters and ingredient disclosure states. Shopping category
pencils open a single shared, keyboard-accessible aisle selector.

The projects summary has a nine-column table, with horizontal scrolling
inside its labeled, keyboard-focusable region. A narrow-screen hint makes that
scrolling discoverable. Column filter popovers sit above the scroll region and
fit inside the viewport; long value lists scroll within the popover.
Descriptions, comments, and write controls remain on
the detail screen. See `schema/project_screens.csv` and
`schema/responsive_screens.csv` for the screen contracts.

## Table filters

Shopping, Recipes and Projects keep the filter forms hidden until a user
opens one. Browsers with native popovers use the built-in overlay. On older
browsers such as iPadOS 15 Safari, Den places one menu above the table,
anchored to the selected header or filter bar button. The fallback works over
both home Wi-Fi and Tailscale. Search, Select all and Apply use the same
choices in either mode. Cancel, Escape, tapping the same button again or
tapping outside discards the draft. Apply, Cancel and Escape restore focus
to the opening control.

The [optional browser check](home_control.md#verification) uses
`isolated_server(python, demo=True)` to start `serve(demo=True)` with
synthetic shopping items, recipes and projects. Both helpers default to an
empty development database. The check exercises the native menus in Chromium
and disables the popover methods to test the fallback at 768×1024 and
1024×768. This checks the fallback logic independently of a physical iPad.

## Verification procedure

Use a fresh isolated development database and synthetic records, including long
unbroken shopping items, recipe names, ingredients, project names, and comments.
Populate a month with generated, manual, skipped, past, and future days. Never
copy household data into the browser fixture. Keep screenshots and runtime
receipts in an ignored development directory.

Review the home, planner, shopping, recipes, recipe add/edit, project list/detail,
and informational pages at 320, 375, 390, 430, 667, 768, 820, 992, 1024, 1280, and
1920 CSS pixels. Include short landscape height, touch emulation, and enlarged
text. Check Chromium, Firefox, and WebKit when available.

Verify all seven calendar headers share a row and fit the viewport; detect page
overflow and clipped form/action content. Open every modal and reach its footer
by scrolling. Read a full meal name, edit a future date, cancel/confirm a skip,
and inspect a past date. Check Enter/Space, Escape, restored focus, the expanded
mobile menu, and scrolling to the table's final column. Check that both Den TV
links lead to the same player and remain reachable on short phones. Check the empty planner
for script errors. Restart the development server after template edits because
template caching remains enabled with DEBUG false.

Run the checks in `CONTRIBUTING.md`. Browser emulation verifies these layouts
and interactions; actual household-device and installed-service checks remain
separate, as described in `hardening-verification.md`.
