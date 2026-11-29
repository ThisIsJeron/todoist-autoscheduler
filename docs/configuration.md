# Configuration

Configuration is one TOML file. It is looked up in this order:

1. `--config PATH`
2. the `TODOIST_AUTOSCHEDULER_CONFIG` environment variable
3. `~/.config/todoist-autoscheduler/config.toml`

Start from [`config/example.toml`](../config/example.toml). Only the three top-level keys marked required must be set; everything else has a default.

Secrets do not go in this file. The Todoist token is read from the `TODOIST_API_TOKEN` environment variable.

## Top level

| Key | Default | Meaning |
|---|---|---|
| `account` | required | Google account whose calendars are read, as signed in to the calendar CLI |
| `timezone` | required | IANA timezone your day runs in, e.g. `Europe/Berlin` |
| `todoist_calendar` | required | ID of the Google calendar that Todoist's integration writes to. See [installation.md](installation.md#2-turn-on-todoists-google-calendar-integration) |
| `calendar_cli` | `"gog"` | Name or path of the [gogcli](https://github.com/openclaw/gogcli) Google Calendar CLI |
| `calendar_events_command` | unset | A command to read calendar events with instead of gogcli. See [calendar.md](calendar.md#using-something-else) |
| `cache_file` | `~/.cache/todoist-autoscheduler/classifications.json` | Where LLM classifications are cached. Only written when an LLM is configured |

## `[scheduling]`

| Key | Default | Meaning |
|---|---|---|
| `slot_minutes` | `30` | Tasks start on multiples of this, and the time reserved for a task is rounded up to it |
| `earliest_hour` | `10` | No task starts before this hour |
| `latest_hour` | `20` | Tasks must end by this hour |
| `offline_latest_hour` | `22` | Later end of day for physical tasks, which cannot use work hours |
| `lunch_start` / `lunch_end` | `"12:00"` / `"13:00"` | Never scheduled into |
| `lookahead_days` | `5` | How many days to schedule, counting today |
| `default_duration_minutes` | `30` | Duration when nothing else says |
| `start_after_event` | unset | If a calendar event whose title contains this text ends before lunch, the day starts when it ends. Example: `"gym"` |

## `[work]`

| Key | Default | Meaning |
|---|---|---|
| `start` / `end` | `"09:00"` / `"17:00"` | Work hours |
| `weekdays` | `[1, 2, 3, 4, 5]` | Work days as ISO weekday numbers, Monday = 1 |
| `avoid_for_offline_tasks` | `true` | Keep physical tasks out of work hours. Set to `false` to treat all tasks alike |

## `[labels]` and `[keywords]`

These add to the built-in lists in [scheduling-rules.md](scheduling-rules.md#online-or-physical); they do not replace them.

| Key | Meaning |
|---|---|
| `labels.online` | Extra label names that mark a task as doable online |
| `labels.offline` | Extra label names that mark a task as physical |
| `keywords.offline` | Words or phrases that mark a task as physical when they appear in its title or description. Matched as whole words, case-insensitive |

```toml
[labels]
offline = ["garden", "workshop"]

[keywords]
offline = ["bike", "lawn mower"]
```

## `[llm]`

Off unless `command` is set. See [classifier.md](classifier.md).

| Key | Default | Meaning |
|---|---|---|
| `command` | unset | The model command as a list of arguments. `{prompt}` and `{model}` are filled in. If no argument contains `{prompt}`, the prompt is sent on stdin |
| `model` | `""` | Substituted for `{model}`, and part of the cache key, so changing it re-classifies tasks |
| `timeout_seconds` | `20` | Per call. A batched call gets 5 more seconds per task |
| `enabled` | `true` | Set to `false` to keep `command` in the file but not use it |

## `[completed_tasks]`

| Key | Default | Meaning |
|---|---|---|
| `action` | `"keep"` | What to do with calendar events for completed tasks: `keep`, `all_day` or `delete` |
| `lookback_days` | `30` | How far back to look for such events |
| `lookahead_days` | `30` | How far ahead |
| `max_mutations_per_run` | `25` | If a run would change more events than this, it changes none and exits with an error |

## A fuller example

```toml
account = "you@example.com"
timezone = "Europe/Berlin"
todoist_calendar = "abc123@group.calendar.google.com"

[scheduling]
earliest_hour = 8
latest_hour = 19
lunch_start = "12:30"
lunch_end = "13:15"
start_after_event = "gym"

[work]
start = "08:30"
end = "16:30"

[keywords]
offline = ["bike"]

[llm]
command = ["llm", "-m", "{model}", "{prompt}"]
model = "gpt-4o-mini"

[completed_tasks]
action = "all_day"
```
