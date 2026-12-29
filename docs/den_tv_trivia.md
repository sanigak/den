# Den TV trivia

Doc ID: `den_tv_trivia`

## Bank

The web channel uses `infonet/myapp/tv_trivia.json`. The initial bank
contains 200 short questions across 16 categories. It includes 16 New
York questions and local subjects such as Forest Hills Stadium, the
Ramones, Flushing Meadows and Louis Armstrong’s home in Corona.

The array groups entries by subject for editing. The channel controls
the running order and timing. A question occupies the first 15 seconds
of a 30-second slot. The answer and a short explanation follow in the
second half. The player needs no live trivia service and collects no
responses.

## Sources

The questions and reveal copy were written for this channel. The bank
mixes general knowledge, familiar games and works of art, wordplay and
short arithmetic problems. Embedded links on 63 of the initial cards
give readers and editors places to check a fact or explore the subject.
Examples include the [Queens Museum’s model](https://panorama-digital-twin-beta.queensmuseum.org/the-panorama.html),
[NASA’s Venus overview](https://science.nasa.gov/venus/venus-facts/),
[the Smithsonian’s flamingo guide](https://nationalzoo.si.edu/animals/news/why-are-flamingos-pink-and-other-flamingo-facts)
and [CERN’s history of the Web](https://home.cern/science/computing/the-birth-of-the-web/).
Common knowledge and self-contained puzzles may omit a source. No
external text, images or scripts need to be loaded to play a round.

## Editing

Use the [bank contract](schema/den_tv_trivia.csv). Add one plain-text
question with a single defensible answer. Give the reveal a short
explanation, a second clue worth sharing or the calculation behind
the answer. Include the exact rule set, units or edition when they
affect the result. Avoid changing rankings and time-sensitive facts.
Check specialized claims and prefer a direct HTTPS primary reference.

Validate the UTF-8 JSON, lengths, case-insensitive question uniqueness
and source links before packaging. Try the longest question and reveal
in narrow portrait and shallow landscape views. Check the synchronized
change at 15 seconds and the next card at 30 seconds. Use isolated data
and the checks in [Den TV](den_tv.md#verification).
