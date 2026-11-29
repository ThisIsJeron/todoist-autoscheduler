# Usage

There are two commands. Both run once and exit.

| Command | What it does |
|---|---|
| `todoist-autoscheduler` | Gives date-only tasks a time; re-places its own placements that conflict or were missed; reconciles calendar events for completed tasks |
| `todoist-overdue` | Moves overdue tasks to today, then runs `todoist-autoscheduler` |

Both need `TODOIST_API_TOKEN` in the environment and a [config file](configuration.md).

## todoist-autoscheduler

```bash
todoist-autoscheduler --dry-run     # show what would change; write nothing
todoist-autoscheduler               # schedule today and the next few days
```

A run prints one line per decision:

```
--- 2030-01-07 ---
↷ Skipping by label: Renew passport (task 8Jx4mVr9)
Found 2 eligible Todoist task(s), 0 of them being re-placed
Scheduling from 10:00
📅 Write Q3 report [120m; online/work-hours-ok; heuristic; Defaulted to internet-capable heuristic.] → 15:00–17:00 on 2030-01-07 (task 8Jx4mVr2)
⚠ No free 60m block for: Clean garage
```

### Flags

| Flag | Meaning |
|---|---|
| `--config PATH` | Config file. Default: `$TODOIST_AUTOSCHEDULER_CONFIG`, else `~/.config/todoist-autoscheduler/config.toml` |
| `--dry-run` | Show changes without writing to Todoist, the calendar, or the classification cache |
| `--lookahead-days N` | Days to schedule, starting today (overrides `scheduling.lookahead_days`) |
| `--json` | Print a machine-readable report on stdout; progress goes to stderr |
| `--reconcile-only` | Only reconcile completed-task calendar events; schedule nothing |
| `--completed-action {keep,all_day,delete}` | Override `completed_tasks.action` for this run |
| `--reconcile-lookback-days N` | Override `completed_tasks.lookback_days` |
| `--reconcile-lookahead-days N` | Override `completed_tasks.lookahead_days` |
| `--reconcile-max-mutations N` | Override `completed_tasks.max_mutations_per_run` |

`python3 -m todoist_autoscheduler` is the same as `todoist-autoscheduler`.

### Completed-task reconciliation

When you complete a task, Todoist's calendar event for it stays on your calendar. Every run looks for those events and applies `completed_tasks.action`:

- `keep` (default): leave them alone.
- `all_day`: turn the event into an all-day event on the same date, so it stays as history but no longer blocks time.
- `delete`: remove the event.

`--reconcile-only` does just this step and is cheap enough to run every 30 minutes:

```bash
todoist-autoscheduler --reconcile-only --completed-action all_day --dry-run
todoist-autoscheduler --reconcile-only --completed-action all_day
```

The safety checks are described in [scheduling-rules.md](scheduling-rules.md#completed-task-events).

## todoist-overdue

```bash
todoist-overdue --dry-run    # count overdue tasks; write nothing and do not schedule
todoist-overdue              # move overdue tasks to today, then schedule
```

A task is overdue when the date part of its due date is before today in your configured timezone. Tasks due today or later, undated tasks and completed tasks are untouched. Recurring tasks keep their recurrence rule; only the current occurrence moves.

If an update fails, the command stops there. Updates that already succeeded are not rolled back, and the scheduler is not run.

Flags: `--config PATH` and `--dry-run`, as above. Output is always one JSON object.

## JSON output

### `todoist-autoscheduler --json`

```json
{
  "ok": true,
  "dryRun": false,
  "scheduledCount": 1,
  "unscheduledCount": 1,
  "scheduled": [
    {
      "id": "8Jx4mVr2",
      "content": "Write Q3 report",
      "date": "2030-01-07",
      "minutes": 120,
      "start": "2030-01-07T15:00:00-05:00",
      "end": "2030-01-07T17:00:00-05:00",
      "policy": "online/work-hours-ok",
      "source": "heuristic"
    }
  ],
  "unscheduled": [
    {
      "id": "8Jx4mVr5",
      "content": "Clean garage",
      "date": "2030-01-07",
      "minutes": 60,
      "reason": "no free 60m block"
    }
  ]
}
```

- `policy` is `online/work-hours-ok` or `offline/avoid-work-hours`.
- `source` says where the duration and online/offline verdict came from: `heuristic`, `llm`, `fallback`, sometimes with a suffix such as `llm+heuristic` when a rule overrode the model.
- `reflowed: true` appears on a task that was moved out of an earlier slot.
- `failed: true` appears on an `unscheduled` entry when the write to Todoist failed; `reason` holds the error.

With `--reconcile-only` the report is `{"ok": true, "reconciledCount": N}`.

The report contains task titles. Keep that in mind before sending it to a log service or a chat channel.

### `todoist-overdue`

```json
{"ok": true, "dryRun": false, "date": "2030-01-07", "overdueCount": 2, "updatedCount": 2,
 "autoscheduled": true, "scheduledCount": 2, "unscheduledCount": 0}
```

### Errors and exit codes

| Exit code | Meaning |
|---|---|
| 0 | Everything succeeded |
| 1 | A fatal error, or at least one task write failed |

A fatal error prints `ERROR: ...` on stderr and, with `--json`, `{"ok": false, "error": "..."}` on stdout. A failed write for one task does not stop the run: the other tasks are still scheduled, and the report has `ok: false` with the failed task listed under `unscheduled`.

## Environment variables

| Variable | Meaning |
|---|---|
| `TODOIST_API_TOKEN` | Required. Your Todoist API token |
| `TODOIST_AUTOSCHEDULER_CONFIG` | Config file path, used when `--config` is not given |
| `TODOIST_AUTOSCHEDULER_LLM` | Set to `0` to skip the LLM for one run even if one is configured |
