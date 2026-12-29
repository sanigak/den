# iPhone check-ins with Scriptable

Doc ID `phone_ios`

## Setup

This optional route uses [Scriptable](https://apps.apple.com/us/app/scriptable/id1405459188)
to handle the two HTTPS requests for each check-in. Use one method per phone
so that duplicate automations do not compete. Leave the Den rule in
**Watch only** while testing.

1. On the iPhone, connect Tailscale and open Den over HTTPS. Complete
   phone enrollment in Home Control. If this phone is already enrolled
   for Home or away, keep its existing registration.
2. Copy the Scriptable text from this phone's setup page. In Scriptable
   tap **+**, paste the text and name the script **Den arrival**.
   Keep it private. It contains the household server address and this
   enrollment's number.
3. Tap the play button inside Scriptable while the phone is unlocked.
   Allow access to your Den host if prompted. Running without a parameter
   here sends a connection test and displays the result. The test leaves
   the phone's home or away status unchanged.
4. In **Shortcuts → Automation**, choose **Arrive** and select Home.
   In the blank automation add **Text** with `home` in lowercase. Below
   it add Scriptable's **Run Saved Script** and choose **Den arrival**.
   Expand the arrow, choose **Input Type → Text** and add one Text Input
   row if needed. Tap the row, then **Select Variable** and the blue
   [Text token](https://support.apple.com/guide/shortcuts/use-variables-apdd02c2780c/ios)
   under the first action. Keep **Open When Run** (older **Run In App**)
   and **Show When Run** off. Save, reopen and check for the blue token.
   If the action instead has a parameter field, supply `home` directly.
5. Create a second automation for **Leave** at the same location. Use
   the same script with parameter `away`. Use Any Time for both triggers
   and keep weekday or hour restrictions in Den. A morning
   departure must still reach Den for an evening arrival to count.
   Apple documents [adjusting the boundary](https://support.apple.com/guide/shortcuts/travel-triggers-apd8ebfc4e8e/9.0/ios/26)
   on the phone. Den receives no coordinates, street address or Wi-Fi name.
6. Choose **Run Immediately** where available and allow locked execution
   if needed. Apple describes [automatic triggers](https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/ios)
   and [iOS 26 automation settings](https://support.apple.com/guide/shortcuts/apd602971e63/9.0/ios/26).
   To test while unlocked, temporarily set the first Text box to `test`
   and tap play in Shortcuts. Restore `home` or `away` before saving.
   Running with either of those values sends a real check-in.

Check the phone status in Den after each run. During the first real trip,
check departure over cellular and arrival near the door. Test with the
phone locked. If needed, review [Tailscale VPN On Demand](https://tailscale.com/docs/features/client/ios-vpn-on-demand?tab=ios)
for both Wi-Fi and cellular. A Wi-Fi connection by itself is no proof
of a new arrival. A phone going offline does not tell Den it left.

## Check-in

Scriptable exposes [shortcut inputs](https://scriptable.app/docs/reference/args/)
through `args.shortcutParameter` and `args.plainTexts`. The script accepts a
single exact value as a parameter, a one-item list or a single Text Input.
If both fields supply a value, they must agree. It rejects action extensions,
multiple items and unknown commands before making requests. Keep the script
out of the share sheet. Running it directly without input performs only a test.

The script uses [Scriptable Request](https://scriptable.app/docs/reference/request/).
It fetches a fresh CSRF cookie and token from the verified listener, then
posts an empty body to the selected phone report URL. It supplies no device
identity headers. The Den server checks the Tailscale identity and the
enrollment number. The script sends no location data or time, follows no
redirects, requests no lighting command, saves no token and schedules no
retry. A separate enabled arrival rule can run a scene after a real report.
See the [phone client contract](schema/phone_ios.csv).

If delivery is unconfirmed, check the status on Den before trying again.
A response can be lost after the server accepted a report. Disable both
automations in Shortcuts to pause reporting. Disconnect this phone in Den
to revoke access. After enrolling again, replace the old script with the
new copy for this phone.

## Troubleshooting

If Shortcuts reports a launch error while locked, check **Open When Run**
in both actions and **Allow Running When Locked** under Privacy if available.
A generic Scriptable action error alone does not identify which step failed.
First run **Den arrival** directly, then use `test` in Shortcuts. Neither
test updates the last report. A temporary **Time of Day** automation with
the same actions, `test`, **Run Immediately** and **Show Notification**
set to the script result can check locked operation. Remove it afterward.
If only the automation fails, check that the Text token persisted and
that Tailscale is available at the boundary. Changes to this template do
not update a copy already saved in Scriptable.

## Verification

```powershell
node scripts/check_phone_ios.js
```

The check runs the template in Node with simulated Scriptable objects.
It exercises both states, duplicate reports, a manual connection test,
text and list inputs, conflicting inputs, action extensions, redirects,
invalid responses, stale enrollment errors and
transport failures. It makes no network requests. A physical iPhone is
needed to verify iOS permissions, timing and background execution.
