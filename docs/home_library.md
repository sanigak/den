# Content library

Doc ID: `home_library`

Den Admin → Content library lets a Home Control administrator browse prior
household entries and the shared Den TV bulletin schedule. The library
has no restore, publish or playback actions. It uses the display timezone
from `DEN_DISPLAY_TIME_ZONE` and never embeds remote photos or source links.

## Requests

The admin route calls `library(request)` at `/control/admin/library/`.
GET and HEAD use the same access rules as Den Admin. A local, isolated
development instance without a device map uses the demo administrator.
The view supports ordinary links and a search form without JavaScript.
Search terms appear in the browser URL and may remain in browser history.

- `section` selects `tv`, `groceries`, `meals` or `recipes`. Den opens
  Den TV when a snapshot path is configured and Groceries otherwise.
- `q` accepts up to 100 printable characters. Searches apply to the
  selected section. Switching sections clears filters and pagination.
- `window` optionally filters Den TV by Eligible, Expired or Upcoming.
- `page` starts at 1. Each page holds up to 20 matches. Paging retains filters.

Unknown or repeated parameters and invalid values return 400. Past the
last page, the library returns 404. A missing or unreadable export shows
a notice on the TV tab even if the old page has disappeared. The other
sections continue to work. Authorized POST requests return 405.

## Household history

`archived(section, query)` reads rows with a removal timestamp in descending
order of removal time and ID. Groceries search the saved entry and aisle.
Meals search the original recipe name, plan type or ISO calendar date.
They retain that name if a recipe is later renamed. Recipes search name
and protein type. Expand an archived recipe to see its ingredients.
Removal attribution is visible when recorded. Device identifiers stay private.

See [shopping history](shopping_list.md#history), [meal history](meal_planner.md#history)
and [recipe history](meal_planner.md#recipe-history) for retention semantics.

## Den TV snapshot

An optional `tv_library_file` property in the protected JSON selected by
`DEN_SECRET_FILE` supplies the single path used by `DEN_TV_LIBRARY_FILE`.
Omit it to keep TV disconnected. A configured value must be an absolute
path string or Den rejects it at startup. Use a regular local `.json` file
outside the checkout, static roots, backups and published release. Grant
the Den service read access only to this file and traversal to its directory.
Keep the directory under administrative control. UNC paths and symbolic
link files are rejected. The browser cannot supply a path.

Generate a private snapshot on the station host using its existing
`bulletins.py list` command in the Den TV project directory. Use the
station's Python environment and a private destination already prepared
for this export. The station may record the list command in its own
editorial log. Den never invokes that command or opens the station database.
For example, with `$destination` set to the protected absolute file path,
PowerShell can replace the snapshot after a successful export.

```powershell
$catalog = python -B bulletins.py list
if ($LASTEXITCODE -ne 0) { throw 'Den TV export failed.' }
$tempFile = "$destination.new"
Set-Content -LiteralPath $tempFile -Value $catalog -Encoding utf8
[System.IO.File]::Move($tempFile, $destination, $true)
```

This replacement example uses PowerShell 7. Set the directory's inherited
permissions so replacement files retain the same restricted access.
Restart Den after changing the configured path. Refreshing the file at
the same path takes effect on the next TV request.

`tv_snapshot(filename, query, window)` loads a UTF-8 array with optional BOM,
up to 4 MiB and 5,000 unique bulletin IDs. `bulletin(row, now)` validates
the display fields and offset timestamps in the [schema](schema/home_library.csv).
One invalid entry rejects the snapshot. The notice omits payloads,
exception details and filesystem paths. Den discards URL, venue and
photo fields. Search covers the title, detail, notice, area, source and
displayed desk name. The newest scheduled starts appear first.

The snapshot timestamp is the file modification time. A card is eligible
from its start up to but excluding its expiry. This schedule cannot
confirm actual playback. All household displays share the same catalog.
Refreshing the export picks up corrections and withdrawals. Den TV retains
expired cards, replaces edited IDs and removes withdrawn cards from its
catalog. The snapshot has no revision or per-screen history.

## Verification

Run `python manage.py test myapp.test_home_library` in an isolated
development environment. Use temporary synthetic data for the TV file and
database. Test authorization, search, pagination, invalid exports, missing
configuration, and both narrow and wide layouts.
