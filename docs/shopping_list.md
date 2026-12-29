# Shopping list

Doc ID: `shopping_list`

## Entry

A valid POST to `/shopping/` creates an item. The meal planner's existing
add-to-shopping POST creates one row per new ingredient and recipe combination.
It classifies the ingredient itself and keeps the recipe title in the displayed
item text. Transfers use active calendar assignments and skip rows already on the list.

Both paths apply local aisle rules and save all new rows within the capacity
transaction. Unknown items initially use Other. After that transaction commits,
`categorize_unmatched(entries)` takes each new item and its ingredient text.
When AI is enabled, it sends distinct unmatched names in batches of up to 15.
`classify(names, api_key)` returns one validated aisle per name in input order.
Duplicate ingredient names share a result within the transfer.

Each batch runs outside the SQLite write transaction. A failed call, invalid
response, busy worker, or exhausted budget leaves the affected rows in Other.
Successful calls update the effective aisle only on active items without a manual correction. Removing an item
while classification is running takes effect immediately. Details of the worker
and its limits are in [security](security.md#ai-categorization).

## Aisle rules

`rule_category(text)` returns an aisle or None for the existing AI fallback.
It normalizes accents, case, plurals, and common grocery aliases. Quantities
and packaging such as “two rolls of” can precede the name. Parenthetical
shopping and recipe notes are ignored. A storage qualifier such as “(frozen)”
is retained. “With” and “for” can introduce a flavor or intended use. An ending
such as “lemon scented” or “peach flavor” describes the product before it.

The matcher works back from the last recognized product word and chooses the
longest phrase ending there. Almond butter belongs in Pantry, almond butter
cookies in Snacks & Candy, and cocoa body butter in Personal Care. Families of
products share rules for preparation and packaging. For example, apricots,
dried apricots, and frozen apricots go in three different aisles. Canned and
jarred foods generally go in Pantry. Canned drinks and pet food keep their own aisles.

Unknown tokens are checked against a grocery spelling index for dropped,
inserted, substituted, or swapped letters. Longer words can also match a unique
consonant pattern with similar spelling. Neighboring words can disambiguate a
candidate in a known phrase. A three-letter typo alone or competing phrase
interpretations can yield None. These checks operate on a working copy of the
name. The stored item retains its original spelling.

The household master list is kept in `local/grocery_master_list.csv`, outside
the published file set. It combines saved shopping entries, recipe ingredients,
and candidate items from the grocery CSV. Rows sourced only from the CSV are
labeled `grocery_items.csv (catalog fixture)` for review, not treated as
confirmed household staples. Each row has one canonical item, its aisle, source
lists, and original values. Case, misspelling, and package-size variants are
grouped under their canonical item. The format is described in the
[master-list schema](schema/grocery_master_list.csv).

## Validation

Run `python scripts/validate_grocery_rules.py local/grocery_master_list.csv`.
The command scores each canonical item and each semicolon-separated original
value against its labeled section. It reports correct assignments, wrong aisles,
and fallbacks separately. Some originals repeat their canonical spelling, so
the two totals are reported independently. The command uses only the local
classifier. Synthetic tests cover additional products and unfamiliar spellings
in every aisle, ambiguous inputs, and the shopping-entry fallback.

## Existing items

Migration 0011 fills each prior row with `legacy_category(content)` using the
original rules preserved in `myapp/grocery_rules_v1.py`. It ignores a trailing parenthesized recipe annotation and uses
Other for unmatched names. The original text, timestamp, and ID are preserved.
For pre-category backups, fingerprinting derives the same expected category.
After migration the fingerprint includes the stored category, including AI labels.
Later improvements to the entry classifier apply to newly added items.

## History

Migration 0012 keeps every existing item active with its original ID, text, aisle,
and creation time. Older rows have unknown addition sources and devices. Items
permanently deleted before this migration are absent from the live database.

Each addition creates its own row. Manual entry, meal planner transfers, and
demo seeds record their source. An enrolled device using the Tailscale HTTPS
address can supply a verified household name and stable device ID through the
same registry used for project comments. Den snapshots both values at the time
of each action. An ordinary LAN connection, shared device with no recognized
assignment, or stale registry leaves the identity fields empty. An assigned
device identifies its configured owner, who may differ from the person holding it.

An empty `removed_at` marks an active item. Remove, Clear List, and Smart
Export & Clear stamp the server time in UTC, the removal method, and the
available device identity. A bulk action stamps its rows together. The first
removal is final for that row. Re-adding the same item starts another row.
History stays in the database and its backups. Only active rows appear in the
table, counts, exports, planner duplicate checks, and 2,000-item capacity check.

## Table controls

Clear List, Smart Export, and Smart Export & Clear appear in that order below
the page title whenever the list has active items. Item, Category, and Date & time added
have the same sortable headings and searchable value filters as Projects.
The initial order follows the aisle walking order, then oldest first within each
aisle, with insertion ID breaking timestamp ties. Sorting Category uses that
same aisle order; sorting Item remains natural text order. Sorting Date & time
added uses the full instant.
Dates display in the household time zone, including its abbreviation. Filters
group timestamps by the displayed minute, while sorting uses the full instant.
Filters combine across columns. Clear all filters preserves the applied sort.
Removing a row updates available filter values and counts. Downloads and
clear actions always operate on the whole list, including filtered-out rows.

## Category corrections

The pencil next to each aisle opens a selector showing the original classification
method. Saving sends a CSRF-protected POST to `/shopping/<id>/category/` with
one known `category`. An invalid aisle returns 400 and a missing or archived
item returns 404. A correction saves the effective aisle and appends the old
aisle, new aisle, UTC timestamp, and available device owner and ID in one transaction.
Saving the same aisle again is a no-op. Explicitly confirming a pending fallback
also protects it against a late provider response. Sorting and export use the saved aisle.

`classification_fields(ingredient)` captures the exact rule input on both entry
paths. Each new row records a local rule match or a rule miss, the latter with
its LLM outcome, disablement, limit, error or pending state. The automatic result
and its timestamp remain distinct from the effective aisle even if a correction
or removal arrived first. A successful LLM response of Other is recorded.
Migration 0014 leaves unavailable provenance on older items blank.

Run `python manage.py grocery_rule_review` against the chosen private data directory
from the installed application. It emits one JSON object per rule miss or corrected
item, including archived items. Each line includes the original input (stored item
text for legacy rows), automatic result, latest saved aisle, correction sequence
and today's local rule result. Use corrected examples to check proposed rule changes
and review unconfirmed LLM suggestions before adding them to the private master list.
The command runs locally and makes no writes or provider requests.

## Export

Choose **Smart Export** to download a printable checklist. Open the PDF in a
browser or PDF viewer and choose Print. **Smart Export & Clear** asks for
confirmation and also archives the exported rows. Both download
`shopping_list_YYYY-MM-DD.pdf` with the date in the household time zone.

`shopping_pdf(items, today)` renders the active list in memory as a US Letter
PDF. The header shows the date and total item and aisle counts. Read down
the left column, then the right. Each nonempty aisle has a bold heading
matching the saved Category column, including manual corrections. Unrecognized
labels fall under Other. Items stay in entry order within their aisle, each
with a separate checkbox. Duplicates and planner recipe names stay visible.
Headings repeat when an aisle continues in another column or on another page.

ReportLab renders the headings directly and escapes item text as literal
content. The checklist uses bundled Nunito, with Windows Malgun Gothic and
Segoe UI Emoji for supported East Asian text and symbols when installed.
Some fractions print as digits and a slash. Each row wraps within one column.
Both exports work offline, without reclassifying entries or calling a provider.

`POST /shopping/smart-export/` returns the PDF and leaves the list active.
`POST /shopping/download-and-clear/` prepares the PDF and archives only
the exported IDs in one transaction. A generation failure rolls back the clear.
Archival records when Den prepared the response; the browser handles saving it.
Both POST actions return 400 for an empty active list.

The read-only `GET /shopping/download/` still delivers
`shopping_list_YYYY-MM-DD.txt` in UTF-8, including an empty file for an empty
list. It writes the original text of each item in aisle and entry order without
headings. Both formats include all active rows even when filtered or over 32 KiB.
