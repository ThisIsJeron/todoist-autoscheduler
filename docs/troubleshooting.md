# Troubleshooting

Start with `todoist-autoscheduler --dry-run`. It prints one line per decision and writes nothing.

## Errors

**`ERROR: No config file at ...`**
There is no config where the scheduler looked. Create one ([installation.md](installation.md#5-create-your-config)) or pass `--config PATH`.

**`ERROR: Config file ... is missing required key(s): ...`**
`account`, `timezone` and `todoist_calendar` must all be set at the top of the file, above the first `[section]`.

**`ERROR: TODOIST_API_TOKEN is required for Todoist API access`**
The token is not in the environment of the process running the command. This is common under cron and systemd, which do not read your shell profile. See [automation.md](automation.md#keeping-the-token-out-of-your-crontab).

**`ERROR: 'gog' is not installed or not on PATH`**
Install the calendar CLI ([installation.md](installation.md#3-install-and-sign-in-to-the-calendar-cli)). If it is installed under another name or outside `PATH`, set `calendar_cli` in the config to its name or full path. Under cron, add its directory to `PATH`.

**`ERROR: ... did not print a JSON list of calendar events`**
Your `calendar_events_command` ran but its output was not a list of events. Run the command by hand with a calendar ID and a time window and check what it prints; see [calendar.md](calendar.md#using-something-else).

**`ERROR: Command failed (...): gog calendar events ...`**
The calendar CLI ran but failed; its own message follows. Usually the account is not signed in or the sign-in expired. Run `gog auth doctor --check`, and check that `account` in the config matches the account you added.

**`ERROR: Failed to fetch Todoist tasks: HTTP 401 ...`**
The token is wrong or was reissued. Copy it again from Todoist > Settings > Integrations > Developer.

**`ERROR: Refusing N completed-task calendar mutations; limit is ...`**
The completed-task cleanup would change more events than `completed_tasks.max_mutations_per_run`, so it changed none. Review with `--reconcile-only --dry-run`. If the list is right, raise the limit for one run with `--reconcile-max-mutations N`.

## Nothing gets scheduled

- `Found 0 eligible Todoist task(s)`: no active task is due on that day without a time. Tasks that already have a time, tasks with no date, and overdue tasks are not eligible. Run `todoist-overdue` to bring overdue tasks to today.
- `↷ Skipping by label`: the task has a `noschedule`, `no-schedule` or `manual` label.
- `⚠ No free Nm block`: the day has no gap that long inside your window. Check `earliest_hour`, `latest_hour`, lunch and work hours in the config, or shorten the task with a duration label.
- For today, scheduling starts from the current time, so a run in the evening has little room left.

## Tasks are scheduled, but do not show on the calendar

Placing a task only sets its time in Todoist; Todoist's integration puts it on the calendar. Check in Todoist under Settings > Calendars that Google Calendar is connected and **Sync tasks to calendar** is on, and that the calendar named Todoist still exists in Google Calendar.

## Tasks land at the wrong time

- **Outside work hours when they should be inside:** the task was classed as physical. The dry-run line shows why, for example `offline/avoid-work-hours; heuristic; Looks like an errand or place-based task.` Add an `online` label to the task, or set `work.avoid_for_offline_tasks = false` to turn the distinction off.
- **Inside work hours when they should be outside:** add an `offline` or `errand` label, or add a word from the title to `keywords.offline`.
- **Every unlabelled task is outside work hours, and lines say `fallback`:** an LLM is configured and the call is failing. The warning on stderr says why. Fix the command or remove `[llm] command`; see [classifier.md](classifier.md).
- **On top of a calendar event:** the event is probably marked Free, declined, or all-day; those do not block time. See [scheduling-rules.md](scheduling-rules.md#what-counts-as-busy).
- **Hours off by a fixed amount:** `timezone` in the config is wrong.

## A task keeps moving

The scheduler re-places tasks it placed itself when a calendar event overlaps them or their slot has passed. To pin one, remove its `autoscheduled` label. To stop a task being scheduled at all, add `noschedule`.

## A task has the wrong duration

Add a duration label (`@45m`) or write the duration in the title (`[45m]`). Both override any estimate. The reserved calendar time is rounded up to `slot_minutes`.

## The completed-task cleanup does nothing

`completed_tasks.action` defaults to `keep`. Set it to `all_day` or `delete`. Only events that pass every check in [scheduling-rules.md](scheduling-rules.md#completed-task-events) are changed; recurring tasks never are.

## Asking for help

Open an issue with the output of the failing command run with `--dry-run`. Remove task titles you would rather not share, and never include your API token.
