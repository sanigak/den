# Forest Hills on Den TV

Doc ID: `den_tv_forest_hills`

## Local guide

The shared [Den TV channel](den_tv.md) includes a Forest Hills guide for
newcomers. Its starter deck is
[`tv_forest_hills.json`](../infonet/myapp/tv_forest_hills.json).
Each card suggests a concrete outing, a small activity or a way to find
the next local event. The source opens the relevant venue, organizer,
specialist guide or government record. A viewer can research an idea from
home, share an upcoming lead or try it in person.

The [field contract](schema/den_tv_forest_hills.csv) covers the packaged
guide. The web service generates QR codes from the same destination as the
tap target. Keep dates, ticket availability, offers and one-off announcements
in the timed story feed. The packaged deck remains useful while the desktop
publisher is offline.

## Choosing a lead

- Start with a Forest Hills place, organizer or entrance someone can locate.
  For activities on a neighborhood boundary, name the actual park or site.
- Mix quiet solo stops, group activities, food, classes, practical help,
  outdoor exploration, local history and opportunities to contribute.
  Include options that someone can research or enjoy without a reservation.
- Suggest a useful detail to share, such as how to join, the first thing to
  order or which entrance to use. Never imply that a visit has taken place.
- Before turning a lead into a dated story, verify the year, actual location,
  availability, cost, registration, accessibility and age limits with the host.
  A venue’s archive can contain last year’s dates or events at other branches.
- Keep the source link public, direct and free of user identifiers. Never
  submit a registration form or publish to social media from the player.

## Source review

The initial 27 destinations were checked on 2026-12-22. The table records
the facts used for each idea. Suggested activities are editorial ideas.
The sources do not guarantee open seats or a current performance.
Review links and copy when updating the channel or when a viewer reports
a stale listing. Retire leads whose venue, program or eligibility changes.

| Reference | What was checked |
| --- | --- |
| [AdvoCat Rescue](https://www.advocatrescue.org/foster-volunteer) | Volunteer roles, foster model and age limit. [Local base](https://www.advocatrescue.org/) |
| [Lagman Lounge](https://www.lagmanloungeny.com/) | Handmade noodles, manty and Queens Boulevard address |
| [NYC Bird Alliance](https://nycbirdalliance.org/events-birding/birding-resources/birding-in-nyc/birding-in-queens/forest-park) | Eastern Forest Park entrance, Yellow Trail, oaks and seasonal pond |
| [FoHi Improv](https://www.fohiimprov.com/classes) | Community Night games, house team and adult admission |
| [GrowNYC](https://grownyc.org/locations/forest-hills-greenmarket/) | Sunday market, location, holiday notices and expected producers |
| [New York City Council](https://legistar.council.nyc.gov/LegislationDetail.aspx?GUID=2F447F43-0984-4C41-89DA-E37166F74840&ID=2775552) | Ramones Way designation and school intersection in the council record |
| [Elly’s Arts & Crafts](https://ellysarts.com/) | Clay handbuilding, painting, booking and studio location |
| [Women’s Club of Forest Hills](https://wcforesthills.org/chapters/cards-games/) | Game lunches, mah jongg lessons and community house address |
| [Cinemart Cinemas](https://www.cinemartcinemas.com/about-us/) | Opening year and original theater name |
| [Queens Distance Runners](https://queensdistance.org/weekly-runs/forest-hills-community-run/) | Route, distance and beginner level. The club lists two different weekdays, so use its current event link. |
| [New York State Senate](https://www.nysenate.gov/newsroom/press-releases/2026/joseph-p-addabbo-jr/senator-addabbo-recognizes-eddies-sweet-shop) | Previous name, family and renaming story from the state’s registry announcement |
| [Forest Hills Green Team](https://www.fhgt.org/) | Landscaping at Yellowstone and street care on Metropolitan |
| [Parkside Players](https://www.parksideplayers.com/) | Productions and founding year. [Venue and cross streets](https://www.parksideplayers.com/about-us.html) |
| [Queens Community Board 6](https://www.nyc.gov/site/queenscb6/resources/libraries.page) | Two branch addresses and phone numbers |
| [Forest Hills Stadium](https://www.foresthillsstadium.com/calendar/) | Venue calendar and show details for planning ahead |
| [André’s Bakery](https://www.andresbakery.org/pastries) | Strudel sizes and Forest Hills location. [Hungarian bakery background](https://www.andresbakery.org/) |
| [Commonpoint](https://www.commonpoint.org/program/swim-classes-and-lessons-forest-hills) | Central Queens adult beginner swimming and registration |
| [Forest Hills Asian Association](https://fhaa11375.org/events) | Examples from the association’s own event archive |
| [Royal Collectibles](https://royalcomicsnyc.com/about-us/) | Comic selection. [Store address](https://royalcomicsnyc.com/contact-info/) |
| [Prince Tea House](https://www.princeteahouse.com/locations) | Forest Hills location and branch menu |
| [Masbia](https://www.masbia.org/volunteer_signup/) | Kitchen and greeting roles, Queens option. [Local kitchen address](https://www.masbiaqueens.org/location_and_hours) |
| [Painting with a Twist](https://www.paintingwithatwist.com/studio/queens-forest-hills/) | Guided painting, materials and same-day take-home |
| [Queens Community Board 6](https://www.nyc.gov/site/queenscb6/about/forest-hills.page) | Description of Metropolitan Avenue shopping |
| [Forest Hills Bagels](https://www.fhbagels.com/) | In-house morning baking and spread menu |
| [Forest Hills Concert Series](https://www.presbyfh.org/concert-series) | Local artists, venue and concert mailing list |
| [Queens Community Board 6](https://www.nyc.gov/site/queenscb6/meetings/meeting-agendas.page) | Board agenda archive and links to minutes |
| [Keuka Kafe](https://www.keukakafe.com/menu) | Wine list, cheese board and location. Availability varies. |

## Verification

Parse the UTF-8 array and apply the length and field rules in the schema.
Check for duplicate titles or destinations. Confirm the web library returns
one decodable QR image per entry. Use isolated data for playback tests.
Inspect a long example at phone width and check that following the source
is a deliberate action.
