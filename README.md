# todoist-autoscheduler

Give your date-only Todoist tasks a time, in the gaps of your Google Calendar.

You give tasks a due date. `todoist-autoscheduler` reads your calendar, picks a free slot for each task, and sets the time and duration in Todoist. Todoist's calendar sync then shows them on your calendar.

A Monday with hour-long meetings at 10:00 and 14:00, and work hours 9 to 5:

| Task due Monday, no time | Result |
|---|---|
| Write Q3 report (p1, `@120m`) | 15:00-17:00, the first two-hour gap |
| Reply to landlord | 11:00-11:30 |
| Pick up dry cleaning | 17:00-17:30, errands stay out of work hours |
| Renew passport (`@noschedule`) | left alone |

- Works around meetings, tasks that already have a time, and lunch.
- Places urgent tasks first and keeps physical errands outside work hours.
- Moves its own placements when a meeting lands on them or the slot passes. Tasks you timed yourself are never moved.
- `todoist-overdue` rolls overdue tasks to today and schedules them.

> **It writes to your Todoist:** due times, durations, and an `autoscheduled` label on tasks it places. Start with `--dry-run`.

## Quickstart

You need Python 3.11+, Todoist's Google Calendar integration, and the standalone [`gog`](docs/calendar.md) calendar CLI. If any of those is new to you, follow [docs/installation.md](docs/installation.md) instead.

```bash
uv tool install git+https://github.com/ThisIsJeron/todoist-autoscheduler   # or: pipx install git+...

export TODOIST_API_TOKEN=your-token   # Todoist > Settings > Integrations > Developer

mkdir -p ~/.config/todoist-autoscheduler
curl -fsSL https://raw.githubusercontent.com/ThisIsJeron/todoist-autoscheduler/main/config/example.toml \
  -o ~/.config/todoist-autoscheduler/config.toml
# edit the three required values: account, timezone, todoist_calendar

todoist-autoscheduler --dry-run   # preview, writes nothing
todoist-autoscheduler             # apply
```

Then run it on a schedule with cron, systemd, launchd or an AI agent: [docs/automation.md](docs/automation.md).

## Task hints

Hints are optional. A hint always beats a guess.

| To | Do this |
|---|---|
| Set the length | add a label such as `@30m` or `@90m`, or write `[45m]` or `(2h)` in the title |
| Mark it online or physical | add label `@online`, or `@offline` / `@errand` |
| Never schedule it | add label `@noschedule` |
| Pin a task the scheduler placed | remove its `autoscheduled` label |

The full list is in [docs/scheduling-rules.md](docs/scheduling-rules.md).

## Docs

[Installation](docs/installation.md) · [Usage](docs/usage.md) · [Configuration](docs/configuration.md) · [Scheduling rules](docs/scheduling-rules.md) · [Automation](docs/automation.md) · [Calendar access](docs/calendar.md) · [Classifier (optional LLM)](docs/classifier.md) · [Troubleshooting](docs/troubleshooting.md)

Not supported: task dependencies, calendars other than Google, moving a task to a different day.

## License

[MIT](LICENSE). Contributions welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).
