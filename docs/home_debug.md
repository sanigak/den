# Home diagnostics

Doc ID `home_debug`

## Diagnostics

Open **Den Admin → Diagnostics** from the administrator device. Choose a
stage to narrow the list. Select a trace to follow the work from one
request or one worker cycle. For a command, copy the event number into
**Event**, clear the other filters and refresh to follow delivery across
separate requests. The initial view shows the newest 150 matches among
2,000 in-memory entries from this process. A restart clears this view.
The admin page reports any file write errors from the handler.

`TraceMiddleware` gives each /control/ request a new random 12-digit hex
correlation code. It appears in the `X-Den-Trace` response header. A
`span()` isolates concurrent requests and worker cycles. `trace(stage,
**fields)` accepts only a fixed stage and permitted numeric, boolean,
route, error type and categorical fields. It drops other values before
either destination sees the record. Event, listener and rule numbers are
local database keys. They can be correlated with other private household
records. HTTP failures have a status even if another middleware handled
the exception. Condition and request timing can reveal activity.

For example, a listener report can generate `request.start`,
`listener.receive`, `listener.change`, `signal.ingest`, `rule.evaluate`,
`condition.check`, `rule.check`, `rule.dispatch`, `history.record`,
`output.queue` and `request.finish`. Look for `output.claim` and
`output.ack` under the event number. An acknowledgment confirms a client
result. A missing acknowledgment can mean the action happened but its
reply was lost. Rule diagnostics distinguish a pause, invalid conditions,
stale readings, a missed window and a prior daily match.

The history switches control transition details. With history off for
a given input, Den omits the listener change record for it. Operational
logs still include request timing, counts, permission checks and rule
outcomes. Logs exclude report payloads, recorded media, coordinates,
paths, names, network identities, exception messages, cookies, URLs,
keys and form contents. Never publish diagnostics or deployment evidence.

## Files

`serve_application()` calls `configure(folder)` for production with a
home administrator and `DEN_LOG_DIR`. The private UTF-8 JSON lines file
`home-debug.jsonl` uses DEBUG level with UTC timestamps to milliseconds,
a 2,000,000 byte rotation threshold and three backups. It is separate from
the request logs, database history and the clients' [local files](den_agent.md).
An unavailable file leaves in-memory diagnostics working. Other environments
keep only the bounded recent entries. Django's debug mode stays off.
See [the schema](schema/home_debug.csv) for details.
