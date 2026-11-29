# Scheduling rules

This page says exactly what the scheduler does, so you can predict it. Setting names like `earliest_hour` refer to [configuration.md](configuration.md).

## Which tasks get scheduled

For each day from today through the next `lookahead_days - 1` days, a task is scheduled on that day when all of these hold:

- it is active (not completed or deleted);
- its due date is that day;
- its due date has **no time**;
- it does not carry a `noschedule`, `no-schedule` or `manual` label.

Label names are matched case-insensitively.

Tasks with no due date, tasks due further out, and overdue tasks are left alone. `todoist-overdue` is the command that moves overdue tasks to today.

A task is only ever placed on the day it is due. If that day is full, the task stays date-only and is reported as unscheduled. It is never pushed to another day.

## Which tasks get moved

A task that already has a time is never touched, with one exception: tasks the scheduler placed itself.

Every task the scheduler places gets an `autoscheduled` label. A task with that label is placed again, on the same day, when either:

- an outside calendar event now overlaps it (other Todoist tasks do not count as conflicts), or
- its slot has ended today and the task is still open.

When it is re-placed it keeps its current duration. If there is no free slot, it stays where it is.

To pin a task the scheduler placed, remove its `autoscheduled` label. To hand a task you timed yourself over to the scheduler, add the label.

## What counts as busy

- Every timed event on any calendar of the configured Google account.
- Every Todoist task that already has a time, for its duration (`default_duration_minutes` if it has none). This holds even before Todoist has mirrored it to the calendar.
- Lunch, `lunch_start` to `lunch_end`.
- For physical tasks only: work hours on work days.

Not busy:

- all-day events;
- events marked "Free" in Google Calendar;
- cancelled events and events you declined;
- working-location markers;
- events with 🆓 in the title, and Reclaim "free" or "habit" blocks.

## Where a task goes

Tasks for a day are placed one at a time, each taking the earliest free slot that fits, starting from:

- `earliest_hour`; or
- the next slot boundary after now, for today; or
- the end of the `start_after_event` event, if you set one and such an event ends before lunch.

A task must end by `latest_hour`, or by `offline_latest_hour` if it is physical. Slots start on multiples of `slot_minutes`, and the time reserved is the duration rounded up to a multiple of it.

The order tasks are placed in:

1. Todoist priority, p1 first.
2. Tasks labelled `deepwork` or `deep-work` first; tasks labelled `errand` last.
3. Longer tasks first, so they get the big gaps.
4. Alphabetical.

Because urgent tasks claim slots first, the tasks left unscheduled on a full day are the low-priority ones.

## How long a task takes

The first of these that applies:

1. A duration label: `15m`, `30m`, `45m`, `60m`, `90m`, `120m`, `180m`.
2. A duration written in the title or description: `duration: 90m`, `(2h)`, `[45m]`, `@2h`.
3. A duration at the very end of the title: `Clean garage 2 hours`. A number elsewhere in the title is not read as a duration (`Pay $200 min payment`).
4. The LLM's estimate, if one is [configured](classifier.md).
5. A keyword guess: "quick" or "minor" means 15 minutes; "email", "reply" or "call" at most 30; "write", "research", "debug" or "fix" at least 60; a long description at least 60.
6. `default_duration_minutes`.

Durations are kept between 15 minutes and 8 hours. Units can be written `m`, `min`, `mins`, `minutes`, `h`, `hr`, `hrs`, `hours`.

The scheduler writes the duration to the task along with the start time.

## Online or physical

Every task is classed as either doable online (computer or phone) or physical (you have to be somewhere). Physical tasks are kept out of work hours on work days and may run until `offline_latest_hour`. Set `work.avoid_for_offline_tasks = false` to turn the distinction off.

The first rule that matches decides:

1. Label `internet`, `online`, `computer` or `remote`: online.
2. Label `offline`, `errand`, `physical`, `home`, `chore` or `car`: physical.
3. The title starts with a remote action (email, reply, respond, call, research, debug, write, review, pay, schedule, book): online, even if it mentions something physical. "Research brake pads" is online.
4. It reads like an errand: groceries, pickup, drop-off, post office, DMV, curbside, mail, "return" something, or "at" a store or a named retailer: physical.
5. It reads like a home or car job (laundry, vacuum, dishes, garage, brake, oil change, outlet, or clean/fix/repair/install/mount followed by a room, the car or an outlet), or it contains one of your `keywords.offline`: physical. A title starting with buy, purchase or order is exempt: "Buy outlet cover" is an online order.
6. Otherwise: online.

You can add your own labels and keywords in the [`[labels]` and `[keywords]`](configuration.md#labels-and-keywords) settings.

With an LLM configured, the model is asked about every task, and its verdict replaces rules 3 and 6. Three things still override it:

- Labels (rules 1 and 2) always win.
- If rules 4 or 5 say physical, the task is physical whatever the model says.
- A plain "buy X" with no store or place is online whatever the model says.

If the model is configured but the call fails, tasks that only rule 6 would have decided are treated as physical for that run, so a guess never puts a personal errand in your work day. The failure is not cached; the next run asks again.

## Recurring tasks

Only the current occurrence gets a time. The recurrence rule is sent back unchanged with the update, so "every Monday" stays "every Monday".

## What is written to Todoist

One update per task, containing the due date and time (with the task's existing timezone and recurrence), the duration, and the task's labels plus `autoscheduled`. Nothing else on the task is changed.

A write that fails with a network error or a 5xx response is retried up to three times. Retries are safe: Todoist ignores a repeated command with the same ID. If it still fails, that task is reported as failed and the run continues with the others.

## Completed-task events

Each run compares recently completed tasks against events on the Todoist calendar and applies `completed_tasks.action` (`keep`, `all_day` or `delete`). The default, `keep`, changes nothing.

An event is only ever changed when all of these hold:

- its organizer is the calendar you configured as `todoist_calendar`;
- its description is exactly a Todoist task link, and nothing else;
- the linked task is completed, and is not active again;
- the task is not recurring, and neither is the event;
- the event is not cancelled.

Anything that fails a check is left alone. If a run would change more than `max_mutations_per_run` events, it changes none and stops with an error, so a bad match can never wipe a calendar.
