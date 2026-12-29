# Phone arrivals

Doc ID `phone_arrivals`

## Setup

Open **Home Control → Set up phone arrivals** over Tailscale HTTPS on each
phone. On a new device the page shows its own ID. In **Den Admin → Listeners**
enroll that ID with **Home or away** alone. Enrollment permits a report.
It installs nothing and never looks up a phone's location.

The same setup URL on the phone now shows a connection test and device-specific
setup for [iPhone](phone_ios.md) and [Galaxy](phone_android.md). The iPhone
template and Galaxy download contain the server origin and a registration
number. Neither contains a reusable login credential. Use a single reporting
method per phone. Tailscale must be available during Wi-Fi and cellular use.
Run the phone-side test before relying on background automations. A successful
browser test proves only that the current browser can check in.

Each person sets a home boundary on their own device and chooses whether
to enable both entry and exit. Let these report throughout the day. Restrict
the lighting time window in the Den routine instead. An administrator can
select the phone arrival trigger, choose weekdays and a scene, and start
with **Watch only**. Check the first real departure, return and routine
decision before enabling lights. Two phones have independent states.

## Delivery

The iPhone and Android clients fetch a fresh token from `GET /control/listener/`
and send a single empty POST to the URL for the current enrollment and
report. Each request must come from that same verified device. The existing
CSRF cookie, token header, same-origin and write budget checks apply.
The setup page also generates a separate matching CSRF cookie and header
for clients that support fixed request headers. Copy the complete set from
one page load and use an empty JSON object. These values are independent of
the browser session. A matching pair does not authenticate a device.

The server accepts test, home and away. Test checks enrollment and delivery
without changing any Home Control state or activity. All three POSTs count
toward the request budget. A client should check the JSON reply and never
replay an old arrival after a timeout. If connectivity fails, use the manual
buttons to report the current state. No phone clock, coordinates, Wi-Fi name,
arbitrary fields or query parameters are accepted at the report endpoint.

## Presence

`phone_status(device, current, now)` returns Home, Away or no recent report.
The state is the last report within 24 hours for this controller, independent
of the PC heartbeat indicator. An observed status is not proof of location.
Repeated Home refreshes the report time without creating an arrival. Home
after Away, a controller change or expiration is a new arrival. Existing
routine schedules, daily limits and pauses still apply. A household-wide
arrival trigger includes all enrolled phones. The setup page also warns
about live routines using this phone as a condition. Admins can opt into
retaining changes in the [household timeline](home_overview.md).

Anyone using the enrolled phone can **Disconnect this phone**. This removes
the listener, clears its signal and disables dependent rules. Administrators
can revoke it from Listeners. Both invalidate the old phone-specific URLs.
Remove the local automations too. If the phone is enrolled again, replace
its setup. Older activity follows [Home Control retention](home_control.md#storage).
The earlier listener form protocol is bound to the current device and scope
without an enrollment number. Remove any legacy automation before reenrollment.

## Verification

Run `python scripts/check.py`, the [browser checks](home_control.md#verification)
and the two platform checks in the linked guides. Automated checks use
isolated data. On each actual handset, verify the phone-side test over
cellular, then check a departure and arrival with the phone locked.
Review the [contract](schema/phone_arrivals.csv) for response details.
