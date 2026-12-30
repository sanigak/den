# Den Bots

Doc ID `den_bots`

## Connection

Den Bots checks SwitchBot Bot button pushers over Bluetooth LE on a signed-in
Windows PC. It runs locally without a hub, a web connection or changes to
the Den service. It never requests pairing, moves an arm, changes settings
or accesses password-protected functions.

From the repository root, set up the separate user environment once.

```powershell
$venv = Join-Path $env:LOCALAPPDATA 'DenBots\venv'
py -3.14 -m venv $venv
$python = Join-Path $venv 'Scripts\python.exe'
& $python -m pip install --only-binary=:all: bleak==2.1.1
```

Open [Den Bots.cmd](../scripts/Den%20Bots.cmd). Choose **1** to listen for
12 seconds. This shows the last six address digits, any registered code,
advertised battery percentage, mode, signal strength and protection flag.
Listening opens no device connection. Silence can mean a busy connection,
poor reception or a depleted battery. Close other Bot connections, check
the battery and try again nearby.

## Registration

1. Match the address ending in the SwitchBot app or compare repeated scans
   with one physical Bot powered off and back on. Never identify a Bot by
   signal strength alone. If the match is unclear, leave it unregistered.
2. Choose **2** to scan again. Enter the six digits and the Bot's permanent
   [inventory code](home_devices.md). Leave the ending blank to cancel.
   One unambiguous match and a valid live reply are required.
3. Choose **3** to check registered Bots, or **4** to exit.

For direct use, run `scripts/den_bots.py` with the environment above.
`--scan` listens, no arguments opens registration, `--add CODE ENDING`
registers an identified Bot and `--check` checks all registrations.
Keep `%LOCALAPPDATA%\DenBots\devices.json` private. It stores full addresses
by code on this PC only. Registration never replaces an entry or edits the
Den inventory. With the helper closed, remove an obsolete entry from the
local map before reusing a code for the same physical Bot.

## Verification

Registration and checks skip protected advertisements and use the
[SwitchBot Bot protocol](https://github.com/OpenWonderLabs/SwitchBotAPI-BLE/blob/latest/devicetypes/bot.md)
to request basic information. A live reply reports battery, mode, firmware
and timer count. The connection then closes. The check cannot confirm arm
movement or the state of an appliance. See [limits and errors](schema/den_bots.csv).

Run `python -B -m unittest discover -s scripts -p test_den_bots.py` for
offline tests using simulated broadcasts, connections and temporary maps.
