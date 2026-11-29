# Calendar access

The scheduler needs one thing from your calendar: the list of events in a time window, as JSON. By default it gets that from `gog`. You can swap in any other command.

## The default: gog

[gogcli](https://github.com/openclaw/gogcli) is a single self-contained binary called `gog`. Its repository sits in the OpenClaw GitHub organisation, but it does not need OpenClaw: it has its own config directory and keeps its sign-in in your system keyring. Anything that can run a program can use it, including cron and any agent that runs shell commands on your machine.

What it does need is a Google OAuth client of your own, which is the fiddly part of [installation](installation.md#3-install-and-sign-in-to-the-calendar-cli). That is a Google requirement rather than a gog one; every other command-line route to Google Calendar asks for the same.

If the binary has another name or is not on `PATH`, set `calendar_cli` in the config.

## Using something else

Set `calendar_events_command` to any command that prints events:

```toml
calendar_events_command = ["/home/you/bin/events.sh", "{calendar}", "{from}", "{to}"]
```

It is run directly (no shell), with these placeholders filled in:

| Placeholder | Value |
|---|---|
| `{calendar}` | a calendar ID, or `all` for every calendar the account can see |
| `{from}` / `{to}` | the window, as RFC 3339 timestamps with a UTC offset; `{to}` is exclusive |
| `{account}` | the `account` from your config |

The scheduler calls it with `all` once per day it schedules, and with your `todoist_calendar` ID once per run.

The command must exit 0 and print JSON: either a list of events, or an object with the list under `events` or `items`. Each event is a [Google Calendar API event](https://developers.google.com/workspace/calendar/api/v3/reference/events#resource). The fields that are read:

| Field | Used for |
|---|---|
| `summary`, `start.dateTime`, `end.dateTime` | the busy block. Events without `dateTime` are all-day and ignored |
| `transparency`, `status`, `eventType`, `attendees[].self` + `responseStatus` | skipping free, cancelled, working-location and declined events |
| `description`, `organizer.email` | recognising events that mirror Todoist tasks |
| `id`, `source`, `recurringEventId`, `start.date` | the optional completed-task cleanup |

Recurring events must be expanded into single events (`singleEvents=true` in the API).

If the command prints anything other than a list of events, the run stops with an error. An unreadable calendar is never treated as an empty one, because that would put tasks on top of your meetings.

### Example: the Calendar API with curl

This script is a starting point and has not been run against a live account. It expects an OAuth access token in `GOOGLE_ACCESS_TOKEN`, and needs `curl` and `jq`.

```sh
#!/bin/sh
# events.sh <calendar-id|all> <from> <to>
set -eu
api=https://www.googleapis.com/calendar/v3
auth="Authorization: Bearer $GOOGLE_ACCESS_TOKEN"
if [ "$1" = all ]; then
  ids=$(curl -fsS -H "$auth" "$api/users/me/calendarList" | jq -r '.items[].id')
else
  ids=$1
fi
pages=$(for id in $ids; do
  curl -fsS -G -H "$auth" "$api/calendars/$(jq -rn --arg v "$id" '$v|@uri')/events" \
    --data-urlencode "timeMin=$2" --data-urlencode "timeMax=$3" \
    --data-urlencode singleEvents=true --data-urlencode maxResults=2500
done)
printf '%s' "$pages" | jq -s '{items: (map(.items) | add // [])}'
```

### What still needs gog

Only the optional completed-task cleanup. With `completed_tasks.action` set to `all_day` or `delete`, the scheduler updates or deletes events through `gog`. With the default, `keep`, a custom events command is all you need.

## Agent harnesses

- **Agents that run commands on your machine** (OpenClaw, Hermes Agent, Claude Code): install `gog` on the host and it works as is.
- **Agents that run in a container** (NanoClaw, or any harness with a Docker backend): the container needs both the calendar command and Google credentials, and some harnesses deliberately keep credentials out of the container. The simplest setup is to run todoist-autoscheduler on the host with cron and let the agent work through Todoist labels. Otherwise, point `calendar_events_command` at a script that reaches the Calendar API the way your harness allows.
