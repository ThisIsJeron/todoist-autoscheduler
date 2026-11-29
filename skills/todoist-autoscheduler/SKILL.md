---
name: todoist-autoscheduler
description: Time-block the user's Todoist tasks into free Google Calendar slots with the todoist-autoscheduler CLI. Use when asked to plan or schedule the day or week, fit tasks around meetings, reschedule overdue tasks, or report which tasks did not fit.
---

# todoist-autoscheduler

`todoist-autoscheduler` gives date-only Todoist tasks a start time and duration in the user's free calendar time. It writes to the user's Todoist. It needs `TODOIST_API_TOKEN` in the environment, the `gog` calendar CLI, and a config file; if a command fails with an `ERROR:` line about one of those, tell the user what is missing rather than trying to work around it.

## Commands

Preview, writing nothing:

```bash
todoist-autoscheduler --dry-run --json
```

Schedule today and the next few days:

```bash
todoist-autoscheduler --json
```

Move overdue tasks to today, then schedule (use this for a morning plan):

```bash
todoist-overdue
```

Each prints one JSON object on stdout. Exit code 0 means success; 1 means a fatal error or at least one failed write.

## Reading the report

```json
{"ok": true, "dryRun": false, "scheduledCount": 1, "unscheduledCount": 1,
 "scheduled": [{"id": "...", "content": "Write report", "date": "2030-01-07", "minutes": 120,
                "start": "2030-01-07T15:00:00-05:00", "end": "2030-01-07T17:00:00-05:00",
                "policy": "online/work-hours-ok", "source": "heuristic"}],
 "unscheduled": [{"id": "...", "content": "Clean garage", "date": "2030-01-07", "minutes": 60,
                  "reason": "no free 60m block"}]}
```

- Tell the user what was placed and when, and list every `unscheduled` task with its `reason`.
- `reflowed: true` means the task was moved out of an earlier slot.
- `failed: true` on an unscheduled task means the write to Todoist failed; say so.
- On `{"ok": false, "error": "..."}`, report the error text.

## Steering it

The scheduler only places tasks whose due date is in the window and has no time. To change what it does, change the task in Todoist first, then run it:

| Goal | Change on the task |
|---|---|
| Set the length | add a label `15m`, `30m`, `45m`, `60m`, `90m`, `120m` or `180m` |
| Can be done at a computer or phone | add label `online` |
| Needs the user somewhere (kept out of work hours) | add label `offline` or `errand` |
| Place it before other tasks | raise its Todoist priority |
| Never schedule it | add label `noschedule` |
| Stop a scheduled task from being moved again | remove its `autoscheduled` label |

If you can judge a task's length or whether it is physical better than a keyword rule would, add those labels before running the scheduler.

## Limits

- A task is only placed on its due date. If that day is full it stays unscheduled; it is not moved to another day. To spread work out, change due dates first.
- Tasks that already have a time are left alone, unless they carry the `autoscheduled` label.
- It does not understand dependencies between tasks.
- Do not run it in a loop. Once per request is enough; every 30 minutes is the most a scheduled job should run it.
