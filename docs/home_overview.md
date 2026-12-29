# Household overview

Doc ID `home_overview`

## Overview

Open **Den Admin → Household & timeline** on an approved administrator device.
The page summarizes the shared home. It reads Den's existing reports without
starting capture, playing sounds, changing lights, messaging devices or
enabling routines. Opening the page never saves a new timeline entry.

**Physical checks** links to guided checks and output tests. Compare phone
check-in times with real arrivals and departures. To test connectivity without
sending a location change, use the connection test on the enrolled phone.
A Home or Away report can satisfy a live routine. Check routine modes before
testing real transitions. Compare sound with speech and silence, camera
readings with a dark and bright wall and an empty and occupied desk, and
output acknowledgements with what actually played on the shared PC.

## Estimate

`estimate(phones, inputs, desks, noise)` is a display-only heuristic. It has
no role in automation, access control or identifying a person. It evaluates
whether someone may be home. Different people being home and away at the
same time is normal. Confidence describes how well the signals agree.
It has no calibrated probability.

- **Likely home** has moderate confidence for an explicit Home check-in
  under 12 hours old. A recent PC input report or an occupied desk raises
  this to high. Both kinds of local evidence together can support moderate
  confidence without a phone, unless all enrolled phones report Away.
- **Possibly home** has low confidence from either an occupied desk or
  recent input alone. A locked or off display disqualifies that PC's input.
- **Likely away** has moderate confidence and requires at least one enrolled
  phone, a usable Away check-in from every enrolled phone under 12 hours
  old, and no conflicting input, occupied desk or room sound activity.
  Visitors, remote control and unattended phones can defeat this inference.
- **Unclear** covers missing evidence and disagreement with unanimous Away
  reports. Quiet, a clear desk, brightness, bulb settings, TV or game state,
  playback and possible door sounds alone cannot prove occupancy or vacancy.

The reasons describe the contributing signals. The age describes the newest
evidence considered, including room activity when it conflicts with Away.
The 12-hour cutoff is specific to this estimate. It leaves check-in display,
arrival handling and rule evaluation unchanged.

## Freshness

`snapshot(current, now)` reads the existing singleton, up to 32 listeners
and configured bulbs. It returns only approved display values. Shared
signals require a matching controller binding and nonnegative age.

| Group | Fresh data | When unavailable |
| --- | --- | --- |
| Phones | Home or Away for up to 86,400 seconds from explicit receipt | Unknown, with the last check-in time when available |
| Computers | Current approved fields under 180 seconds from the PC heartbeat | Hide the sample and retain the last valid receipt time |
| Sound and cameras | Room activity, possible opening, relative light and desk labels each under 30 seconds | No recent reading or candidate |
| Speakers and TV | An output poll under 30 seconds and permission on both sides | Off on PC for a missing local permission or unavailable for no poll |
| Lights | Readback under 90 seconds | Unknown when absent or stale |

Practice bulbs are marked as such. Bluetooth shows the last sent level
with its age. A possible opening disappears here after 30 seconds even
though [routine matching](home_control.md#engine) uses its own window.
Camera uncertainty and calibration labels are valid current readings.
PC activity, room, camera and output reports have independent lifetimes.
Den TV running indicates a reported player state. Speaker or TV availability
indicates a recent receiver poll. Neither verifies what someone heard or saw.

The initial HTML is a dated snapshot. Without JavaScript use **Refresh**.
While visible, the browser requests an update immediately and then after
five seconds or sooner at a reading's expiry. It subtracts request elapsed
time from the display lifetime and uses a four-second timeout. Hidden pages
stop polling. Expiry, hiding, disconnection or a failed request conceals the
data until a fresh reply arrives. Visibility and network return trigger
another check. Filtering and pagination use ordinary links and GET forms.

## Timeline

`timeline(query, current, now)` filters retained `HomeEvent` rows by
household calendar day and category. It uses local midnight through the
next midnight, including both occurrences of a repeated hour. Display times
include the zone abbreviation. Future events and rows older than the
configured retention window are excluded. Ordering uses newest timestamp,
then newest event number. Each page reads at most 21 rows, shows 20 and
uses the extra row for Older. New events can shift page boundaries.

The timeline includes configured display labels, recorded detail and
status. A phone or ordinary PC listener's **Timeline on** reflects
`HomeListener.history`. Room and camera rows independently show
`sensor_history`. These permissions govern new changes. Older entries
follow [Home Control retention](home_control.md#storage). There is no
retrospective import of audio, images or prior device readings.

**Watch only** displays a `would run` decision. **Simulated** describes
practice. Both leave hardware alone. **Sent** means the controller
accepted the request. **Played** and **Resumed** are output acknowledgements.
**Observed** describes a reading and **Reported** a phone update. The
timeline displays the latest outcome attached to each recorded event.

## Requests

`overview(request)` and `status(request)` share `report(request)` and
the [schema](schema/home_overview.csv). The URL configuration wraps both
with `home_control.admin_only`. Only GET and HEAD are accepted. Both
responses use the shared no-store policy. Invalid, repeated or unknown
query fields return 400, non-admin callers receive 403 and unsupported
methods return 405. Shared overload and database handling still apply.
The response omits private node IDs, credentials, controller bindings,
command payloads, media and unapproved sample fields. The server escapes
labels in HTML and the browser updates text using DOM methods.

## Verification

`myapp.test_home_overview` runs in the project's isolated Django test
suite. It covers access, redaction, phone agreement and expiry, independent
permission and report lifetimes, controller differences, timeline bounds
and local daylight-saving transitions. For browser verification, use a
disposable loopback server with synthetic listeners, narrow and desktop
layouts, day and category filters, Older and Reset links and offline and
failed-poll recovery. These checks do not verify physical devices.
