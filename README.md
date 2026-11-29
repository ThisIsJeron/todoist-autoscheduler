# todoist-scheduler

Give your date-only Todoist tasks a time.

`todoist-scheduler` reads your Google Calendar, finds the free slots, and sets a start time and duration on each Todoist task that is due today or in the next few days but has no time yet. Todoist's own Google Calendar integration then shows those tasks on your calendar, so your day is time-blocked without you dragging anything around.

It is a small command-line tool with no dependencies beyond Python. It runs once and exits, so you put it on a schedule (cron, a systemd timer) or let an AI agent run it for you.

> **It writes to your Todoist.** It sets due times and durations on tasks and adds an `autoscheduled` label to the ones it places. Always start with `--dry-run`.

## What it does

- **Schedules date-only tasks** into free time, working around calendar events, tasks that already have a time, and lunch.
- **Keeps physical tasks out of work hours.** Errands and chores go to evenings and weekends; things you can do at a computer can go anywhere.
- **Places urgent tasks first**, so on a full day it is the low-priority tasks that are left without a slot.
- **Moves its own placements when plans change.** If a meeting lands on a task it scheduled, or the slot passes and the task is still open, it finds a new slot. Tasks you timed yourself are never moved.
- **Rolls overdue tasks to today** and schedules them (`todoist-overdue`).
- **Optionally tidies the calendar** by removing or shrinking events for tasks you have completed.
- **Optionally asks an LLM** how long a task takes and whether it needs you to be somewhere. Without one it uses labels and keyword rules.

What it does not do: task dependencies ("B after A"), calendars other than Google Calendar, or moving a task to a different day.

## Example

Monday, with meetings 10:00-11:00 and 14:00-15:00, work hours 9-5:

| Task (due Monday, no time) | Hints | Result |
|---|---|---|
| Write Q3 report | p1, `@120m` | 15:00-17:00, the first two-hour gap |
| Reply to landlord | | 11:00-11:30 |
| Pick up dry cleaning | | 17:00-17:30 (an errand, so after work) |
| Renew passport | `@noschedule` | left alone |

## Quickstart

You need Python 3.11+, Todoist's Google Calendar integration turned on, and the [`gog`](docs/installation.md#3-install-and-sign-in-to-the-calendar-cli) Google Calendar CLI signed in. [docs/installation.md](docs/installation.md) walks through each of these.

1. Install:

   ```bash
   uv tool install git+https://github.com/ThisIsJeron/todoist-scheduler
   ```

   (`pipx install git+https://github.com/ThisIsJeron/todoist-scheduler` works too.)

2. Set your Todoist API token (Todoist > Settings > Integrations > Developer):

   ```bash
   export TODOIST_API_TOKEN=your-token
   ```

3. Create a config and fill in the three required values (Google account, timezone, Todoist calendar ID):

   ```bash
   mkdir -p ~/.config/todoist-scheduler
   curl -fsSL https://raw.githubusercontent.com/ThisIsJeron/todoist-scheduler/main/config/example.toml -o ~/.config/todoist-scheduler/config.toml
   ```

4. See what it would do. Nothing is written:

   ```bash
   todoist-scheduler --dry-run
   ```

5. Do it:

   ```bash
   todoist-scheduler
   ```

6. Run it on a schedule: see [docs/automation.md](docs/automation.md).

## Hints you can put on a task

Everything works without hints, but a hint always wins over a guess.

| To say | Add |
|---|---|
| How long it takes | label `@15m` `@30m` `@45m` `@60m` `@90m` `@120m` `@180m`, or `duration: 90m`, `(2h)`, `[45m]` in the title or description, or a duration at the end of the title (`Clean garage 2 hours`) |
| It can be done at a computer or phone | label `@online`, `@internet`, `@computer` or `@remote` |
| It needs you somewhere | label `@offline`, `@errand`, `@physical`, `@home`, `@chore` or `@car` |
| Schedule it early / late in the day | label `@deepwork` / `@errand` |
| Do it sooner than other tasks | Todoist priority (p1 first) |
| Never schedule it | label `@noschedule` or `@manual` |
| Stop moving a task the scheduler placed | remove its `autoscheduled` label |

## Documentation

- [Installation](docs/installation.md): every way to install, and the one-time Todoist and Google setup
- [Usage](docs/usage.md): commands, flags, and the JSON report
- [Configuration](docs/configuration.md): every setting
- [Scheduling rules](docs/scheduling-rules.md): exactly what gets scheduled, where, and why
- [Automation](docs/automation.md): cron, systemd, launchd, and running it from an AI agent
- [Classifier](docs/classifier.md): plugging in an LLM
- [Troubleshooting](docs/troubleshooting.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The test suite needs no network and no accounts:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

## License

[MIT](LICENSE)
