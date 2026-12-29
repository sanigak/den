# Private Den TV snapshot

Doc ID: `den_tv_export`

## Running

The exporter prepares a private JSON snapshot for the [Den TV feed](den_tv.md).
Run it as the signed-in source user with the same Python environment as
the neighboring `den-tv` checkout. The station's Pillow and ReportLab
packages generate QR codes locally. The exporter imports the sibling's
bulletin and program code directly. It makes no network requests, launches
no player and sets up no scheduled tasks.

From the project root, pass the absolute path of a private JSON file.
This example assumes a protected folder already exists.

```powershell
python -B scripts/export_den_tv.py --destination "$env:LOCALAPPDATA\Den\Private\tv.json"
```

Use an existing private folder outside the published file set. The caller
manages permissions, placement, copies to other machines and refresh timing.
The exporter does not set ACLs or install files into the Den service.
Treat snapshots as household data, including future bulletin copy,
preparation instructions and observed project dates.

## Stories

The exporter reads `bulletins.local.sqlite3` with the station's read-only
`catalog` function. It drops stories at or past the exclusive end time.
Upcoming stories remain available for the feed to schedule. For every
remaining checked row, the station's `live_cards` renders one card at the
later of export time and the start of its eligibility window. Each card
retains its station label and display fields, with the UTC start and
verification times added. A linked story includes the station-generated
PNG data URL. Reminders can omit both the link and QR.

Local stories precede the other desks. Each group follows the station's
area priority, most recently verified first within an area, and original
catalog ID order for ties. The exporter retains only the supported bundled
venue photo paths with their original alt text, credit and source page.
External photos are omitted. It does not copy image files, editorial
notes, publication records, recordings or raw source rows.

## Observations

The sibling's `read_rules` parses optional `prep.local.json`. The export
keeps the decimal recipe identifier, whole-day offset and trimmed message.
Recipe names, schedules and meal assignments stay in Den.

The optional `project-history.local.sqlite3` is opened read-only. A
completed observation needs both the last active date and first completed
date. Only `/projects/N/` and `/projects/N/edit/` become decimal project
IDs. Incomplete observations and unrelated links are skipped. Identical
bounds for the same ID collapse to one entry. Conflicting or reversed
bounds fail the export. The feed uses the interval without inventing an
exact completion date.

## Publication

Missing catalog, rules or history files produce empty lists. The source
checkout itself must be present. The only top-level keys are `version`,
`stories`, `prep` and `history`. Version 1 allows up to 500 unexpired
stories, 500 prep rules and 5,000 project intervals. UTF-8 output may
occupy at most 8 MiB. See the [field contract](schema/den_tv_export.csv).

Validation precedes publication. A destination must be an absent file or
an existing valid version-1 snapshot. The exporter rejects links, unrelated
files, malformed snapshots and missing destination directories. A temporary
file beside the destination is flushed and atomically replaced into place.
Bad data, missing dependencies, excessive size or a failed replacement leave
the previous snapshot in place. Success exits silently with status 0.
Export failures return 1 with a generic message when a console is available.
Invalid command syntax returns 2.

## Verification

Run `python -B -m unittest scripts.test_export_den_tv` from the project
root. These tests use the sibling code and public asset metadata with
synthetic catalogs, rules and history in a temporary directory. They block
network connections and exercise future eligibility, ordering, QR rendering,
photo restrictions, malformed input and failed replacements. They skip if
the sibling code or its Python dependencies are unavailable.
