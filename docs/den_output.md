# Den Output

Doc ID: `den_output`

## Running

On the Windows PC connected to the speaker or display, ask the household
administrator to enable the matching outputs for that PC in Den Admin.
Keep the private Tailscale HTTPS bookmark in `deploy/live-url.txt`.
Use Python 3.14 and keep the launcher, `den_output.py` and `den_agent.py`
together in the project’s scripts folder.

1. Double-click **Den Output.cmd** on that computer.
2. Pick **1** for chimes, **2** for the shared TV program or **3** for both.
3. Check the displayed Den address. Type **YES** to allow those actions
   while the window stays open. Any other answer exits.
4. Leave the window open. Press Ctrl+C to stop. A locally started station
   also stops on normal exit. An already running station stays open.

Opening the menu does not play a sound or open a TV tab. The client has
no automatic startup, inbound port, remote script, volume control or
microphone. [PC readings](den_agent.md) run separately. A shared
speaker or television can be heard or seen by everyone in the room.

## Bigboard preview

Use **Try Den Bigboard.cmd** in the infonet scripts folder for a display
trial. It requires the sibling den-tv checkout and the Python dependencies
listed in its README. It opens the sample station on a Windows-assigned
loopback port. The sample player uses rehearsal meals and projects.
It does not contact Den, accept output cues or change TV settings.
It prints instructions and pauses on a missing station or a station error.

1. Connect the TV or spare monitor to the PC over HDMI. For a compatible
   Fire TV receiver on the same Wi-Fi, enable [display mirroring](https://digprjsurvey.amazon.com/csad/help/node/ToUjwyfVuffzVfbR6b)
   and press **Windows + K** to select it. Close private windows first
   because the desktop may initially be duplicated.
2. Press **Windows + P** and choose **Extend**. Open the preview on the PC.
   Move its browser window to the second screen and press **F**. Verify
   the edges, QR-sized details and legibility from the normal viewing spot.
   Check that playback survives the TV's normal idle period.
3. Close the preview browser tab and its terminal. To show the household
   feed, use **Watch Den TV.cmd** in the sibling den-tv folder. Keep the
   terminal open while watching. Use one player for a shared rotation.
   Independent tabs have separate slide clocks.

An extended screen can still show other windows dragged to that display.
Mirroring may disconnect on sleep or remote input. A dedicated HDMI
input can keep Den available while the regular TV apps are used separately.
The existing service stays on the player PC. An Amazon browser opening its
own localhost cannot reach the station on Windows.

## Chimes

The only speaker cues are Welcome, Soft and Bell. The client synthesizes a
brief mono 22,050 Hz 16-bit WAV in memory with a gradual attack and decay.
Windows plays it synchronously on the default output. The existing device
volume and mute state are left alone. A successful playback call cannot
establish that anyone heard the sound.

## TV

Use the ordinary household station from the sibling `den-tv` folder on
this PC. Install the station's own dependencies as described in its guide.
After upgrading, restart older stations and reload older player tabs once.

The client checks only the ordinary station on `127.0.0.1` port 8765. It
starts the fixed sibling `station.py` with the same Python interpreter only
on a refused connection. A timeout, incompatible page, demo or other service
leaves the request unconfirmed. If the station has not seen an active tab
within four seconds, the helper opens its fixed home page in the default
browser. Keep the player visible to avoid background tab throttling.
This can affect whether a second tab opens or confirmation arrives on time.

The helper writes a single random 32-character value to
`%LOCALAPPDATA%\Den\TV\resume.txt` for at most five seconds of validity.
Only a fresh value can request playback. A same-origin player with a loaded
household feed unpauses its current slide if needed and confirms that
value. The helper checks for the matching receipt before reporting
`resumed`, then clears its own request file. If the helper is interrupted,
an expired request is ignored and can be replaced by the next cue.
No station command changes the lineup, selects content or targets a person.
The archival rehearsal and other ports remain separate. Closing the browser
alone leaves the helper enabled until Ctrl+C.

## Delivery

The client checks `/control/output/` about every eight seconds. Each poll
and acknowledgment independently obtains [CSRF headers](den_agent.md#delivery)
and verifies the returned output scopes before submitting an HTTPS form
to that same route. Only the selected scopes can act. The client rejects
redirects, extra keys, duplicate JSON keys, unrecognized cues, invalid
event numbers and mismatched output types.

Each poll claims at most one command. The helper discards replies older
than ten seconds and ignores previously seen or lower event numbers in
the same session. It records the event number before performing the action.
It sends a single acknowledgment with `played`, `resumed` or `failed`.
A lost acknowledgment can leave a completed action unconfirmed. No
command or acknowledgment is queued or replayed.

Connection failures, HTTP 429 and server errors wait for the next poll.
Other refusals, missing scopes or malformed replies stop the client.
Accepted sessions keep private DEBUG diagnostics in
`%LOCALAPPDATA%\Den\Logs\output.log` with three 1 MiB backups. These record
timings, request stages, HTTP status, output category, outcomes and error
types. The single allowed response reference is a valid
[`X-Den-Trace`](den_agent.md#diagnostics) value for each GET or POST.
The log omits URLs, event and device identifiers, private requests,
response bodies, other headers and exception text. Treat local timing
data as private.

## Verification

Run `python -B -m unittest scripts.test_den_output scripts.test_den_agent`
from the source root and `python -B -m unittest test_playback` in the
sibling station folder. Synthetic tests exercise generated WAV data, mocked
receivers, local handshakes and failure handling. They play no audio and
do not launch the station. See [the contract](schema/den_output.csv).
