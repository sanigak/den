# Hue room Morse playback

Doc ID `hue_morse`

## Playback

This standalone Windows utility uses the [private local pairing](pair_hue.md).
It does not install a service, expose a network endpoint or add a Den routine.
Run a timing preview anywhere with Python 3.14. The preview reads no private
configuration and opens no network connection.

```powershell
python -B scripts/hue_morse.py "FOUR SCORE"
```

The preview counts 27 marks over at least 97 seconds. Use only letters
and spaces. The [international code](https://www.itu.int/rec/R-REC-M.1677-1-200910-I/en)
uses one unit per dot and three per dash. The gaps within letters, between
letters and between words last one, three and seven units respectively.
A unit lasts one second. Up to four individual lamps receive a command
at each transition, within [Hue's suggested rate](https://developers.meethue.com/explore/support/).
Verification and network latency can add time. Missed deadlines never
trigger a burst of commands.

For a live run, check that everyone in the room is comfortable with repeated
brightness changes for that duration. Use a private console. Choose a
selection containing exactly the one to four lights assigned to one room. All must
already be connected, on at 100% and in normal mode. Use the exact room
name from Hue. The example name and label below are illustrative.

```powershell
python -B scripts/hue_morse.py "HI" --source selected --room "Example room"
```

Check the duration, room and count. Type `SEND` to start. A mark dims
the lamps to 85% with a 200 ms fade. Gaps and the final command return
them to 100%. The player addresses the selected lamp IDs concurrently
and never writes to a group. There are no power, color or scene commands.
Readback verifies reported levels on the Bridge. It cannot measure the
visible output or guarantee that lamps transition at the same instant.

## Interruption

Use Ctrl+C in the console to stop. A power or brightness change detected
on a selected lamp also stops playback. Room membership is checked between
commands. Readback allows up to three extra samples when the Bridge still
reports the previous level. Do not edit the room, run scenes or start a
second player during playback. Reads and writes are separate. Manual changes can race
with a command and identical brightness changes cannot be distinguished.

On interruption the utility makes two passes to restore just the selected
lamps still on and near 85%, then checks for lingering dips. An outage, loss of
control, another interruption or abrupt process exit can prevent recovery.
Check Hue directly if the final brightness did not verify. Playback never
restarts by itself. See [the contract](schema/hue_morse.csv).

## Verification

```powershell
python -B -m unittest discover -s scripts -p test_hue_morse.py
```

Tests use artificial rooms and a virtual clock. They cover timing, invalid
messages, room selection, changes to membership and levels, cancellation
and restoration without physical devices.
