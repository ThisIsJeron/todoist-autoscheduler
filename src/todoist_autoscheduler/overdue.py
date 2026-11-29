"""Roll strictly overdue tasks to today, then run the existing autoscheduler."""
from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
import subprocess
import sys

from . import autoschedule
from .autoschedule import update_task_due


def overdue_tasks(tasks, today):
    if not isinstance(tasks, list):
        raise ValueError('Todoist tasks response must be a list')
    selected = []
    seen = set()
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError('Invalid task record')
        if task.get('is_completed') or task.get('checked'):
            continue
        due = task.get('due')
        if due is None:
            continue
        if not isinstance(due, dict) or not isinstance(due.get('date'), str):
            raise ValueError('Invalid task due date')
        # Preserve the existing workflow: compare due.date's DATE portion.
        day = date.fromisoformat(due['date'][:10])
        task_id = str(task.get('id') or '')
        if not task_id or not task_id.isalnum():
            raise ValueError('Invalid task id')
        if day < today and task_id not in seen:
            selected.append(task)
            seen.add(task_id)
    return selected


def run_command(command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        # Do not echo arbitrary command output or task content into error logs.
        raise RuntimeError(f'{Path(command[0]).name} failed (exit {result.returncode})')
    return result


def roll_overdue(*, today, config, dry_run=False, run=run_command,
                 get_tasks=autoschedule.get_todoist_tasks):
    selected = overdue_tasks(get_tasks(), today)  # Validate the entire response before any write.
    counts = {}
    if not dry_run:
        for task in selected:
            update_task_due(str(task['id']), today, None, False, task['due'])
        result = run([sys.executable, '-m', 'todoist_autoscheduler.autoschedule',
                      '--config', str(config), '--json'])
        schedule = json.loads(result.stdout)
        counts = {key: schedule[key] for key in ('scheduledCount', 'unscheduledCount')}
    return {'ok': True, 'dryRun': dry_run, 'date': today.isoformat(),
            'overdueCount': len(selected), 'updatedCount': 0 if dry_run else len(selected),
            'autoscheduled': not dry_run, **counts}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=None,
                        help='TOML config path (same default as todoist-autoscheduler)')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    try:
        # Fail before updates if the subsequent scheduler's config is invalid.
        config = autoschedule.config_path(args.config)
        autoschedule.load_config(config)
        result = roll_overdue(today=datetime.now(autoschedule.TZ).date(),
                              config=config, dry_run=args.dry_run)
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
