# Den TV on Fire OS

Doc ID `fire_tv`

The Windows PC relays the live Den web channel to a private Android app.
Each display can run it as a regular app or an idle screensaver. The PC must be
awake, signed in, connected to the correct Wi-Fi and able to reach Den over
Tailscale. Use displays where showing household information is appropriate.
The app cannot turn on a TV, select an HDMI input or control another device.
A Stick's screensaver is visible only while its input is selected.

## Build

Use Windows, Python 3.14 with `cryptography`, `httpx` and `uvicorn`, JDK 17,
Android SDK Platform 35, Build Tools 35.0.0 and Platform Tools. Keep these
optional tools outside the Den service. The server must already serve the
eight-slot web channel at `/tv/`, with v3 player assets and a v2 program.
Verify the existing private HTTPS bookmark in `deploy/live-url.txt`.

From the project root, substitute the PC's Wi-Fi address and the addresses
of the intended displays in these synthetic examples. Reserve their DHCP
addresses so they stay stable. Use only household equipment you administer.

```powershell
$sdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
$adb = Join-Path $sdk 'platform-tools\adb.exe'
python -B scripts/fire_tv/build.py 192.168.50.10 192.168.50.12 192.168.50.13 `
    --jdk $env:JAVA_HOME --tools "$sdk\build-tools\35.0.0" --platform "$sdk\platforms\android-35\android.jar"
```

The default tool layout under `.local/fire-tv/tools` uses unpacked archives
named `jdk-17*`, `android-15` (build tools), `android-35` and `platform-tools`.
With that layout omit tool overrides, including `--adb` in subsequent commands.
The builder compiles Java and resources, dexes, aligns, signs and verifies.
It reuses the private signing identity, certificate and relay secret on rebuild.
The signing key lets a later installation update an existing app.

Keep **everything** under `%LOCALAPPDATA%\Den\FireTV` private. Both APKs
include a screen credential. Anyone with a copy and access from an allowed
address could view the channel. The app trusts only the generated relay CA,
requires TLS and has no general browsing interface. The CA signing key is
discarded. The server certificate covers the PC address and loopback for
five years. No system-wide certificate or household login is installed.

## Relay

Run in elevated Windows PowerShell as the same signed-in account that built
the APK. Use the Python installation containing the relay dependencies.

```powershell
.\scripts\fire_tv\host.ps1 -Action Install -Pythonw (Get-Command pythonw.exe).Source
```

The limited interactive **Den TV - Fire screens** task starts immediately
and at sign-in. It retries failures every minute up to 120 times. The
**DenTV-Fire** firewall rule admits only the selected program, Wi-Fi interface,
PC address, TCP port 8767 and specified display addresses. Existing tasks,
rules or listeners block setup. A startup failure rolls back new entries.
Check task state, the listener and the firewall filters after installing.
Keep this checkout available to the task. Restart the task after changing
relay code. Leave the general Den LAN listener, Tailscale policy, network
category, router settings and Den service deployment unchanged.

The relay enforces peer address, TLS, Host and a secure HTTP-only cookie.
It fetches allowlisted TV resources through a fresh verified HTTPS request,
without forwarding client credentials or following redirects. The relay
does not write content to disk. See the [contract](schema/fire_tv.csv).
An upstream failure returns 502. Refused routes and clients get 403.

## Setup

Use [Amazon's ADB instructions](https://developer.amazon.com/docs/fire-tv/connecting-adb-to-device)
on each display. Check [the model](https://developer.amazon.com/docs/device-specs/identify-fire-tv-devices)
for Android API 28 or newer. Vega OS cannot run this APK.

1. Open **Settings → My Fire TV** or **Device & Software → About**.
   If needed, highlight the first device row inside **About**, press the
   center Select button seven times and go Back once. Look for
   **Developer Options** in the parent menu.
   If it stays hidden, try **Search Your Settings** for **ADB**. When
   both a TV and a Stick are present, check **Device Type** on the
   About page and use the remote paired with that device.
   The [Developer Tools Menu](https://developer.amazon.com/docs/fire-tv/developer-tools)
   opened by holding Select and Down and pressing Menu is a diagnostic
   overlay. Leave logging, recommendations, proxy and credential tools
   alone. Exit the overlay with Back to find the ordinary settings.
2. Turn on **ADB Debugging** on a trusted network. Find the device's
   address under **About → Network**. Keep the display awake.
3. Run `connect`, approve this computer on the display and retry if needed.
   Inspect `status` before installing. Check the live preview, then press Back.

```powershell
$screen = '192.168.50.12'
python -B scripts/fire_tv/device.py connect $screen --adb $adb
python -B scripts/fire_tv/device.py status $screen --adb $adb
python -B scripts/fire_tv/device.py install $screen --adb $adb
python -B scripts/fire_tv/device.py enable $screen --adb $adb
```

Enable starts a fresh preview that closes after it detects playback. It
backs up the original screensaver selection before writing settings and
verifies each change. On error, check the connection, then use **restore**
on that device. The default selection leaves Ambient Experience alone.
If Ambient takes precedence, restore first, then try `enable` with
`--disable-ambient` only if you want to replace Ambient on that device.
This extra step can require a manual restart. Firmware support varies.

From Home, leave the remote untouched until the usual screensaver time.
Check that Den starts by itself and advances to another slide. Run `status`
while it is visible to check the active dream. Press a navigation button
to dismiss. Check normal sleep, restart behavior and uninterrupted ordinary
video playback past the same interval. Repeat on the other display. Disable
ADB Debugging after verification. The installed app needs no ADB connection.

### Temporary preview

For a temporary USB or Wi-Fi ADB test, build with `--preview`, run
`python -B scripts/fire_tv/relay.py` on loopback in another terminal, and
connect the intended device as above. Use a free port on the device.
This test installs the same package ID, so avoid replacing a working
screensaver with it. Enable rejects this build.

```powershell
& $adb -s "${screen}:5555" reverse --no-rebind tcp:8767 tcp:8767
python -B scripts/fire_tv/device.py install $screen --adb $adb --apk "$env:LOCALAPPDATA\Den\FireTV\DenTV-preview.apk"
& $adb -s "${screen}:5555" reverse --remove tcp:8767
```

Remove the mapping only if this test created it. Stop the loopback relay
with Ctrl+C. Install the permanent APK before testing idle behavior.

## Playback

The noninteractive [DreamService](https://developer.android.com/reference/android/service/dreams/DreamService)
and manual preview share a full-screen WebView. The display hides navigation
and transport controls, gently shifts the header and footer and scrolls tall
cards. It preserves the server clock, program warnings, QR codes and credits.
Select or Back closes the preview. Fire OS controls dream dismissal and power.
The app sends no remote button presses. Installation and screensaver
selection leave the sleep timer unchanged.

The first two distinct live progress samples confirm playback. A stalled or
missing player triggers a new WebView after about 30 seconds. A running
player handles feed outages with station breaks and periodic retries.
Offline slides cannot authorize a screensaver change. If preview never
starts, check the PC task, the Wi-Fi addresses, the certificate dates,
the deployed player asset versions and WebView compatibility.

## Continuous display

Fire OS has separate timers for starting the screensaver and putting the
device to sleep. Both count from the last activity. A five-minute start
and a twenty-minute sleep timer can leave only fifteen minutes of Den TV.
Keep the screensaver start time enabled.

After [setup](#setup), use these commands from the project root for each
selected display. Replace the example address with that display's address.
Enable ADB debugging for setup and turn it off after verification.

```powershell
$screen = '192.168.50.12'
python -B scripts/fire_tv/device.py keep-awake $screen
python -B scripts/fire_tv/device.py status $screen
```

The [Fire TV idle sleep setting](https://stb-tester.com/manual/firetv#waking-from-sleep)
affects the entire Fire device, including idle time outside Den TV. Expect
more power use and longer exposure of household information. You can still
use the remote to sleep the device. A separate TV connected to a Stick
may have its own power timer. This command leaves a sleeping display asleep
and leaves any current app, input and screensaver start time alone.

The helper requires the enabled Den screensaver and a matching setup
backup. It saves the original timer once in a separate private file,
sets `sleep_timeout` to `0` and checks that the power manager reports
an effective sleep timeout of `-1` ms. It attempts rollback on failure.
Unexpected external changes block overwriting the timer. Retain the
backup if a check fails. No APK update, background ADB task or recurring
remote input is required.

To test, wake the device and leave it idle on Fire TV Home. Check for
advancing cards after the old sleep deadline. Run `status` again if
the display goes black or after a firmware update.

To restore just the original idle timer and keep Den TV selected, run

```powershell
python -B scripts/fire_tv/device.py restore-sleep $screen
```

## Restore

Re-enable debugging as needed. Restore each device before uninstalling
the app or removing the PC relay. Full restore first restores any saved
sleep timer, then the original screensaver. Each verified step removes
its own backup. Keep remaining backups after any error. Confirm the original
idle display before removing the app through Fire TV's application settings.

```powershell
python -B scripts/fire_tv/device.py restore $screen --adb $adb
```

After all screens are restored, remove the host task and rule in elevated
Windows PowerShell with the same executable used for setup.

```powershell
.\scripts\fire_tv\host.ps1 -Action Remove -Pythonw (Get-Command pythonw.exe).Source
```

### Address changes

For network changes, certificate expiry or a lost APK, remove the old
host configuration as above. Move `config.json`, `tls.key`, `tls.crt`,
`relay_ca.crt` and old APKs to private offline storage. Keep the signing
files and device backups in place. Rebuild for the current addresses,
install the new relay, then reinstall and verify each display.

## Checks

Run `python -B -m unittest discover -s scripts/fire_tv` with the optional
dependencies from the project root. Device tests
mock ADB. Relay tests use synthetic requests. Never publish credentials,
device IDs, real network settings, captures or household data.
