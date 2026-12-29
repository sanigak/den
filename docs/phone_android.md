# Galaxy arrival shortcuts

Doc ID `phone_android`

## Setup

The phone owner chooses whether to share the phone's Home and Away events.
Start with an enrolled phone and a **Watch only** routine in
[Home Control](home_control.md#signals). Check other enabled routines
before testing. A real Home report can trigger any applicable live rule.

1. On that phone, connect Tailscale and open Den's **Phone setup** page
   at `/control/phone/`. Choose **Download Galaxy shortcuts** under Galaxy.
2. Open [HTTP Shortcuts](https://http-shortcuts.rmy.ch/). In **Import / Export**
   choose **Import from file**, select `den-arrivals.json`, then choose
   **Merge**. **Replace** would erase other shortcuts. Import once. A second
   import creates another set.
3. Run **Den Test** and check the confirmation on screen. This checks a
   complete round trip without posting a presence change. Repeat on cellular
   with Tailscale connected.
4. If the owner wants automatic reports, use [MacroDroid](https://macrodroid.com/)
   to create a geofence around home. Set its entry action to
   **Applications → Tasker/Locale Plugin → HTTP Shortcuts → Execute HTTP Shortcut**
   and select **Den Home**. Create an exit macro for the same area and
   select **Den Away**. See the [plugin instructions](https://http-shortcuts.rmy.ch/advanced).
5. Allow location access for the geofence and check that both macros can
   run while the screen is locked. Confirm the reported state in Den after
   leaving and returning. Keep the manual Home and Away buttons available
   for missed events. Check both Wi-Fi and cellular connectivity.

The [location trigger runs in MacroDroid](https://macrodroid.com/privacypolicy).
These shortcuts do not read or send coordinates. Keep the download private
because it contains the household server address and enrollment number.
Delete the local download after import. To stop sharing, disable the two
macros, disconnect the phone in Den and remove the imported shortcuts.
Re-enrollment requires new shortcuts and reselecting them in the macros.

## Bundle

`myapp.phone_android.bundle(origin, number)` produces a JSON-ready dictionary.
The verified download handler supplies Den's configured Tailscale HTTPS
origin and the requesting phone's own presence enrollment number.
Only a loopback origin with an explicit development port is also accepted
for isolated preview. A phone cannot use the development PC's loopback URL.
Invalid inputs raise `ValueError` before any output is produced.

The format follows the [HTTP Shortcuts 4.10.0 importer](https://github.com/Waboodoo/HTTP-Shortcuts/tree/v4.10.0/HTTPShortcuts/app/src/main/kotlin/ch/rmy/android/http_shortcuts/import_export).
It contains a **Den arrivals** category with three scripting shortcuts.
The importer generates fresh IDs. The download contains no cookies,
tokens, account names or activation rules. Automatic retries, sharing
files into these shortcuts and app event history for them are disabled.

## Requests

Each script uses [sendHttpRequest](https://http-shortcuts.rmy.ch/scripting)
to read a fresh cookie and CSRF token from the listener endpoint.
It posts an empty body to exactly one phone endpoint. Only the CSRF cookie
from that exchange is forwarded. Neither request follows redirects. A
transport error, failed check or unexpected reply shows a generic notice.
The app does not retry. Check Den's state after a lost reply because the
server might already have received the report. Successful Home and Away
reports are silent. See the [contract](schema/phone_android.csv).

## Verification

From the source root with Python 3.14 and Node.js on the path, run

```powershell
python -B -m unittest infonet.myapp.test_phone_android
node scripts/check_phone_android.js
```

The first command checks the schema, target validation and enrollment
paths. The second runs all three generated scripts against mock HTTP
responses. Neither checks app import, background execution, permissions,
geofence accuracy or Tailscale reachability on a physical Galaxy.
