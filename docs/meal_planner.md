# Meal planner

Doc ID: `meal_planner`

## Clear meals

Clear Meals opens a dialog with From and Through date pickers, initially set to
the first and last dates of the displayed month. Both endpoints are included.
Remove all future meals starts tomorrow in `DEN_DISPLAY_TIME_ZONE`. Remove all
meals includes past dates and today. Both shortcuts ask for confirmation.
All three actions include manual selections, generated meals and skip days.
The planner returns to the displayed month and reports how many entries it removed.
Clearing a plan leaves its recipe and any existing shopping items available.

`POST /planner/clear/` accepts an explicit `scope` of `range`, `future`, or
`all`. Only `range` uses `start_date` and `end_date`, both required ISO dates
in the planner's 1900–2100 bounds. A reversed range, invalid date, or unknown
scope returns 400 before any change. An optional ISO `calendar_month` selects
the month for the redirect. Empty matches are a successful no-op.

## History

Each row records one calendar assignment. A null `removed_at` marks an active
row. A partial unique constraint permits one active row per date. All calendar
reads, scheduling decisions, and shopping transfers use active assignments.
Archiving stamps the first removal with one UTC timestamp per update. Planning
the same date again creates a new row.

New assignments record the UTC entry time, action, and recipe name at entry.
Entry and removal each snapshot the verified household name and stable device ID
available to that request. The name comes from the enrolled device's assignment.
Unknown devices and ordinary LAN requests leave the identity fields blank.
Calendar operations accept no client-supplied attribution.

Migration 0013 retains existing IDs, dates, types and recipe links and snapshots
the available recipe names. Existing rows stay active. Their original entry
times, actions and actors were never recorded and remain unknown. Backups retain
every assignment and its metadata. See [the data contract](schema/meal_planner.csv).

## Schedule changes

`generate_meal_plan(start_date, num_days, identity=None)` archives active
generated rows from the start onward and generates the requested number of days,
preserving pins and skips. With no recipes, it makes no changes.

`set_manual_override(meal_date, recipe, identity=None)` archives the previous
assignment and creates a manual selection. Saving the same manual selection twice
keeps the original entry and attribution.

`insert_skip_day(skip_date, identity=None)` shifts the displaced meal and later
generated meals forward around pins and skips. Each shifted entry links back to
its archived assignment, preserving its original date and attribution. The new
skip marker records its own entry. Skipping an existing skip day is a no-op.
Each scheduling action archives and inserts its rows in one transaction.

Removing a recipe archives its active assignments and the recipe in one transaction.
Saved names and recipe links remain available in history.

## Month view

Every monthly view displays 35 consecutive dates, Sunday through Saturday.
Adjacent months have muted cells and show their actual assignments. Four-week
months include a full trailing week. Six-week months have a link for the dates
outside the current window. It moves the five-row window forward or back one
week. The initial window includes today when viewing the current month.
The optional `weeks=first|last` query selects the window. Clear Meals continues
to default to the full selected month, including dates outside the current window.

Protein determines the color of generated meals. Skips are bright red and
manual overwrites bright yellow. The legend and meal dialog identify the colors
in text. Overwrite uses the existing recipe-selection POST and pins the recipe.
Swap meals exchanges two scheduled recipes on different dates from today onward,
retaining each meal's type, color and pinned status. It accepts `date`,
`target_date` and the source `entry_id` at `POST /planner/swap/`. A stale
source, an empty or skipped date, or an invalid pair returns 400 before writes.
`exchange_meals(source, target, expected_id, identity)` archives both original
entries and links both replacements to their predecessors in one transaction.

## Recipe history

Recipes open in a sortable table with collapsed ingredient lists. Cards uses
the same rows, order, expansions and filters. Search includes ingredients.
Protein, rotation frequency, individual ingredient, author and date filters
combine across columns. Ingredients sort by count and filter by ingredient.
Date added filters by the displayed household date and sorts by the full instant.

Create, edit and remove use server timestamps and the existing device identity.
Removing archives the recipe and frees one of the 500 active recipe slots.
Archived recipes are excluded from lists, pickers and generation. Editing,
overwriting with, or removing an archived recipe returns 404. Copies of its
ingredients already on the shopping list remain independent.
Migration 0014 preserves legacy recipes as active and leaves their unknown
creation times and attribution empty. The database retains the recipe contents,
latest edit metadata, and first removal metadata. See [the recipe schema](schema/recipes.csv).
