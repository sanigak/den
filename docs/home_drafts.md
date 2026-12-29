# Routine drafts

Doc ID `home_drafts`

## Grammar

Use a short sentence to fill the Home Control routine editor. These examples
assume the matching scene and trigger are available.

| Sentence | Suggested routine |
| --- | --- |
| Weekdays at 5 pm, run Evening | Monday through Friday at 17:00 |
| Weekends at 19:30, run Movie night | Saturday and Sunday at 19:30 |
| When Phone arrives on weekdays between 4 pm and 8 pm, run Welcome home | A Phone arrival from 16:00 up to 20:00 on weekdays |
| At sunset, run Evening | The configured sunset signal every day |

Replace Phone with the device name shown in the trigger list. An arrival
sentence selects the phone-only trigger. For door confirmation, select the
combined trigger and choose a door in the editor before saving.

- Enter one sentence of up to 200 printable characters. Use a comma, the
  word `run` and the full scene name. Omit trailing punctuation unless it
  belongs to the name. Names containing commas require the regular editor.
- Use `weekdays`, `weekends`, `daily` or `every day`. Omitting the days
  selects the entire week. Put the days before `at` for time and sunset
  routines or after `arrives` for phone routines.
- Use `5 pm`, `5:30 pm` or a 24-hour time such as `17:30`. Arrival windows
  require both times on the same day. The start is inclusive and the end
  is exclusive. A sunset draft uses the 00:00 to 23:59 window.

## Review

`parse_draft(text, triggers, scenes)` matches the full sentence locally.
It uses the current trigger and scene labels, ignoring case and repeated
spaces. Unsupported conditions, ambiguous names and unavailable choices
raise a generic `ValueError`. The parser never calls a model or service.

Every accepted draft starts in **Watch only** and uses the selected scene's
name as its suggested routine name. Review the form, rename the routine
if needed and choose whether to save it. Drafting alone never stores or
executes a routine. See the [field contract](schema/home_drafts.csv).

## Verification

Run `python -B -m unittest infonet.myapp.test_home_drafts` from the repository
root. Tests cover schedule conversion, exact choices, duplicate labels,
unsupported conditions, invalid times and the forced Watch only mode.
