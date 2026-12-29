# PC readings

Doc ID: `pc_signals`

## Readings

Start with [Den PC](den_agent.md#launcher). Each extra reading is opt-in.
`sample(fields, diagnostic=None)` returns only requested, recognized labels.
The optional callback receives a channel key, elapsed seconds, availability
and an error type or empty string. Unavailable readings are omitted. None
of these signals identifies a person or proves anyone is home.

## Display

The probe checks the signed-in session's [lock flag](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/ns-wtsapi32-wtsinfoex_level1_w)
first. A locked session reports `locked` even if its display is off. An
unlocked session reads the initial [power notification](https://learn.microsoft.com/en-us/windows/win32/api/powersetting/nf-powersetting-powersettingregisternotification)
for [session display status](https://learn.microsoft.com/en-us/windows/win32/power/power-setting-guids)
and unregisters after the callback or a half-second wait. A failed
unregistration keeps the callback alive until the next cleanup attempt.
Dimmed screens count as on. Windows may be unaware of a physical monitor's
power switch. Unknown session flags or missing notifications omit the field.

## Audio

The [Windows playback meter](https://learn.microsoft.com/en-us/windows/win32/api/endpointvolume/nn-endpointvolume-iaudiometerinformation)
on the default multimedia render device reports `playing` if any of nine
peak samples spaced 25 milliseconds apart reach 0.001. A full quiet sample
reports `silent`. Meter errors omit the field. Muted output may still
register playback. Exclusive streams, other outputs and sounds between
checks can be missed. The meter supplies levels only. No audio samples,
microphone inputs or application names are requested.

## Foreground

Full screen compares the foreground [client area](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getclientrect)
in screen coordinates with the monitor bounds. All edges must be within
one pixel. A normal maximized window with borders or taskbar usually
reports `no`. Spanning windows and mixed scaling can give imperfect results.

Gaming compares the [foreground executable](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-queryfullprocessimagenamew)
base name locally, ignoring case. Only the foreground process is queried.
Use **G** in the launcher to open `%LOCALAPPDATA%\Den\games.txt` with
the default text editor. This private UTF-8 file contains one exact game
file name ending in `.exe` per line. Blank lines and lines starting with
`#` are ignored. Missing, empty, invalid or oversized lists omit gaming.
The limit is 16 KiB. Never put paths, wildcard patterns or commands here.
Changes apply on the next sample. A minimized game or a launcher under
a different name can report `no`. Foreground changes during the check
discard both foreground readings. No titles, keys or screen pixels are read.

## Station

Den TV checks the static player shell on `127.0.0.1` at port 8765 from
**Watch Den TV.cmd** and then 18765 from the rehearsal launcher. Only
the first 1024 bytes of `GET /` are inspected for the Den TV title and
player script. No redirects, station feed, photos or API data are needed.
Either match reports `running`. Two refused connections report `stopped`.
Socket timeouts are 2.5 seconds per operation. Timeouts, unexpected pages
and other errors leave the state unknown unless
the other port matches. Running means a local station is serving a player.
It says nothing about whether the player is visible, paused or watched.

## Verification

Run `python -B -m unittest scripts.test_pc_signals scripts.test_den_agent`.
The tests use fake Windows calls, loopback replies and temporary fixtures.
They leave physical devices, installed services and private settings alone.
See [the contract](schema/pc_signals.csv).
