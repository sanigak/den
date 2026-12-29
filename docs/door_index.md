# Recorder coverage

Doc ID `door_index`

## Index

`scripts.door_index.index(root, start, end)` lists completed recorder
chunks overlapping a local time window. Supply the archive directory,
one level above its daily folders, and two increasing naive Python
datetimes. The interval includes the start and excludes the end. A
partial overlap returns the original whole chunk. The output is ordered
by start, end and filename.

The index reads directory entries and file metadata only. It never
decodes or copies audio and never opens a microphone or sends a report.
Each immutable `Chunk` carries a private path, local start, local end and
a duration in seconds calculated from the filename. Keep paths in the
local analysis process. Only the [coverage summary](schema/door_index.csv)
is intended for reporting, and even its gap timestamps can be sensitive.

Expected names include the following synthetic examples.

* `2099-01-02/2099-01-02_08-10-22_to_08-15-00.ogg`
* `2099-01-02/2099-01-02_08-10-22_to_08-15-00_2.ogg`
* `2099-01-02/2099-01-02_23-55-00_to_2099-01-03_00-00-00.ogg`

The end date is explicit for a midnight crossing. A numeric suffix of
2 or higher identifies a name collision. Each file must begin on the
folder's date and declare a positive duration up to ten minutes, allowing
partial starts and recovered chunks. The scanner checks the preceding day
if a crossing could extend into the requested interval.

Only regular direct entries in the date folders qualify. The scanner skips
missing dates, symbolic links, junctions, unfinished recordings, invalid
names and invalid spans. Windows cloud placeholder tags alone do not
disqualify regular files. An invalid archive root, invalid time interval
or directory access failure raises `ValueError` without including paths.

## Coverage

`coverage(chunks, start, end)` accepts an iterable of chunks. It clips
each intersecting span to the requested interval, sorts the results, and
merges touching and overlapping spans. `seconds` counts the union once.
`overlap_seconds` counts excess duration including every extra copy.
Three duplicate ten-second spans contribute ten seconds of coverage and
twenty seconds of overlap. A caller preparing a replay should resolve
overlaps first. `gaps` lists pairs of local ISO timestamps in order,
including any missing time at the edges. A missing interval has no audio
evidence and must be excluded from the [replay](door_eval.md#replay).

Filename coverage cannot prove recordings are decodable or continuous.
It gives local wall-clock times to recorder filename precision. Repeated
hours during daylight saving changes and manual clock changes can cause
overlaps, gaps or invalid spans. Inspect these separately before estimating
alerts per hour. Confirm decoded durations before counting evaluated time.

## Verification

```powershell
python -B -m unittest discover -s scripts -p test_door_index.py
```

The tests use temporary synthetic filenames, exercise clipping, midnight
crossings, duplicate spans, invalid intervals and link handling, and
check that indexing does not open file contents.
