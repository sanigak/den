# Den TV web player

Doc ID `den_tv_player`

## Watching

Open **Den TV** in Den or visit `/tv/` on each household display.
Keep the tab visible. The red **Live** button means this screen follows
the shared clock. A screen joining partway through a story shows the
same point in the program as other live viewers with the same feed.
Playback does not need a local station process, a microphone, a camera
or a PC output listener. **Back to Den** returns to the main page.
On small screens the back link uses a left arrow.

| Control | Key | Effect on this screen |
| --- | --- | --- |
| Previous or Next | Left or right arrow | Start the adjacent slide. A paused slide stays paused. |
| Pause or Play | Space | Hold or resume local playback. Space on a focused control activates that control. |
| Go live | L | Rejoin the household clock and request the latest program. |
| Full screen | F | Request browser full screen or return to the ordinary layout. |

Where full screen is unavailable, **Theater view** reduces the surrounding
bars. Use the same control, F or Escape to leave theater view. Browser
full screen, power, input selection, sleep and screen savers depend on
the display. The standalone Windows station and its manual resume helper
remain separate from web playback.

## Clock

The player reads [the program](den_tv.md) using a same-origin GET to
`/tv/program/?v=2`. It uses the feed's server time in Unix seconds, adds
half the observed request duration up to 500 milliseconds, and advances
that reference using the browser's monotonic clock. The displayed date
and time use the feed's household zone. A changed client clock does not
change the live lineup.

Divide that reference by the seconds per slide. The integer part gives
the absolute slide number and the fraction gives progress. The index is
the remainder after division by the number of cards. The whole quotient
selects the lap. The lap chooses the dinner photos, prep cue, rotating
cat and eligible bulletin variant. Expired variants drop out using server
time, including while paused. A bulletin slot without any remaining
choices falls back to a field trip.

The player checks progress approximately every 150 milliseconds and
refreshes just after each live slide boundary. Hidden tabs stop fetching.
Returning to the page requests a fresh clock and feed. A local pause or
skip retains its own position through a refresh, using the same slot or
kind where available. If the slot disappears, local playback moves to
the first slot. Network delay, timer throttling and mid-slide program
edits can briefly separate displays. The player provides slide-level
synchronization without promising frame-accurate timing.

## Rotation

Once per page, the player loads the shared decks from `/tv/library/` before
requesting its first clock sample. A missing or incomplete deck follows
the offline retry path. Once available the decks can also supply cat and
scenery breaks during reconnection. The player needs at least three entries
per deck.

Each deck uses a deterministic Fisher–Yates shuffle seeded by deck and
cycle. Live viewers at the same position see the same selection. Each
complete cycle visits each entry once. If the new first entry would repeat
the previous last entry, exchange the first two entries. Empty bulletin
slots draw from offsets one and two thirds into the scenery deck.

The local playhead controls both halves of a quiz. Before the halfway point
the player renders just the question with a countdown. From 15 seconds
through the end it shows the question, answer and explanation and any source
link. A pause freezes the countdown. Moving back to a question starts it
again. Go live rejoins whichever half the household is watching.

## Layout

The web layout adapts the sibling station's `index.html`, `player.js`
and `player.css`. Meals span three columns on a wide display and stack
on phones. Each starts with a day and compact date, followed by the
recipe headline, stock photo, ingredient list and optional prep cue.
Projects use a single list of up to three items. A linked name opens
that project's detail page. Local reports show a lower third, photo
credit and optional linked QR code. Large or zoomed text may need scrolling
in the center of the screen. The controls stay available while scrolling.
Browser zoom and reduced motion preferences are respected.

Photos load only from Den's local TV static directory. The
[photo catalog](den_tv_photos.md) lists sources, credits and licenses
for meals, venues and station breaks. The lap plus the zero-based day
index selects a dish photo modulo the group size. This keeps live screens
together and varies consecutive appearances. A failed image advances
to the next variant. If no image loads or the recipe is unmatched, the
recipe text stays visible without an image. A failed story photo leaves the text and attribution to
the story source available.

## Wins

On a zero-based lap count, a [project win](den_tv.md#wins) can take
the field trip on even laps. A gym win can take the cat break on odd
laps. Each populated slot advances its wins and original photo deck
independently every other lap. Project comments rotate after a full
pass through the projects. Next titles use the same selection as the
current slide. Both screens use local SVG illustrations and text nodes.
Reduced motion disables the star animation. All eight time slots and
the Fire TV relay routes stay unchanged.

## Privacy and recovery

The player displays household details. Use screens appropriate for those
details. It sends no playback commands, device state, rendering receipts
or other telemetry. It never opens the station's local API, rehearsal
mirror or archive. Feed text becomes text nodes. Source and credit links
require HTTPS, and household links stay on the planner, project list or numeric project detail pages
of this Den origin. Outbound links open separately without a referrer.
QR images use the supplied inline PNG only with an accepted source link.

A feed warning appears in the header. Disconnection, a rejected request,
a ten-second timeout or an unusable response replaces the household
program with local station breaks. The visible page retries every ten
seconds, on reconnect or through **Retry**. Success restores Live.
There is no persistent browser copy of the program or playback position.

## Verification

The isolated home browser check verifies the reveal at 14,999 and 15,000
milliseconds and checks ten successive shuffles for each bank. Use a
temporary Den database and synthetic feed fixtures. Verify all card
kinds, including an expired story while paused, a missing image and an
unavailable feed. Compare two tabs with different device clocks. Pause
one, move it to the next slide and rejoin with **Go live**. Check portrait
and landscape phones, a large display, keyboard controls, actual and
unavailable full screen, and recovery after reconnect. Block external
browser requests throughout. See the [player contract](schema/den_tv_player.csv).
