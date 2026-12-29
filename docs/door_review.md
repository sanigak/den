# Review possible front door sounds

Doc ID `door_review`

## Worksheet

`scripts.door_review.render(events)` returns a self-contained HTML string
for the person who knows the door sound. It uses the standard library.
The caller supplies a list of 1 to 40 candidate events in review order.
Each event must have exactly three fields.

| Field | Content |
| --- | --- |
| `at` | Unique local time of the candidate, formatted as `YYYY-MM-DDTHH:MM:SS.sss` |
| `group` | Brief, printable window description of 1 to 100 characters |
| `samples` | 0.5 to 5 seconds of mono, little-endian signed 16-bit PCM at 8000 Hz, as bytes |

Invalid inputs raise `ValueError` without printing data or producing a partial
worksheet. The caller handles extraction, resampling, permissions and saving
as UTF-8. The generator never accesses recordings, a microphone, Den or a
network service. It stores no files.

Each HTML file **contains private audio** in base64 WAV form. The file is
readable by anyone with access. Use only agreed samples and keep the
worksheet outside the repository, deployed files and cloud-synced folders.
Discard the worksheet after review. No source paths are required.
The embedded waveform uses peak amplitude in 96 bins with square-root
compression and a separate scale for each clip. It shows timing within
that clip. Bar heights cannot establish relative volume across clips.

## Review

1. Open the worksheet locally in a browser with JavaScript enabled.
2. Select **Play clip** or press **P** to hear the current clip. Repeat to
   pause or resume. No clip starts automatically.
3. Select **Door opening** (1), **Door closing** (2), **Other** (3) or
   **Unsure** (4). Use **Other** for another door if you can tell the
   difference. Choosing a label advances to the next clip and stops playback.
4. Use **Skip**, the arrow keys or the clip menu to move without labeling.
   To correct a label, return to the clip and choose again or clear it.
5. Select **Download labels** and confirm the download before closing.
   The worksheet keeps edits in the open tab. Reloading loses edits.

The [export](schema/door_review.csv) is a JSON list of `at` and `label`
objects in original order, with unmarked clips omitted. It contains no
samples, group names or predictions. Times can reveal household activity.
Keep the labels private too. The worksheet starts no training or reporting.

## Verification

Run the isolated unit checks from the source root.

```powershell
python -B -m unittest discover -s scripts -p test_door_review.py
```

With Playwright and Chromium available, run the optional browser check.

```powershell
python -B -c "from scripts.test_door_review import browser_check; browser_check()"
```

Tests use only synthetic data. They check timestamp validation, WAV fidelity,
envelope generation, quoting, content restrictions, manual playback,
navigation, label correction and downloaded JSON. They do not establish
the identity or source of a sound.
