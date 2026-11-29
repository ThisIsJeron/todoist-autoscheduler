from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from todoist_autoscheduler import overdue


class OverdueTests(unittest.TestCase):
    def tasks(self):
        return [{'id': 'Old1', 'due': {'date': '2026-09-15T23:30:00-07:00', 'is_recurring': True,
                                     'string': 'every! 2 weeks', 'lang': 'en', 'timezone': None}},
                {'id': 'Today2', 'due': {'date': '2026-09-16T01:00:00-07:00'}},
                {'id': 'Future3', 'due': {'date': '2026-09-17'}}, {'id': 'NoDue4', 'due': None},
                {'id': 'Done5', 'is_completed': True, 'due': {'date': '2026-09-14'}}]

    def run_flow(self, tasks=None, dry_run=False, fail_update=False):
        calls = []
        def run(cmd):
            calls.append(cmd)
            return SimpleNamespace(stdout=json.dumps({'scheduledCount': 1, 'unscheduledCount': 1}))
        def get_tasks():
            calls.append('read tasks')
            return self.tasks() if tasks is None else tasks
        def update(*args):
            calls.append(args)
            if fail_update:
                raise RuntimeError('synthetic update failure')
        with patch.object(overdue, 'update_task_due', side_effect=update):
            result = overdue.roll_overdue(today=date(2026, 9, 16), config=Path('config/example.toml'),
                                         dry_run=dry_run, run=run, get_tasks=get_tasks)
        return result, calls

    def test_strict_local_date_boundary_undated_completed_and_recurring(self):
        result, calls = self.run_flow()
        self.assertEqual(result['updatedCount'], 1)
        self.assertEqual(calls[1], ('Old1', date(2026, 9, 16), None, False, self.tasks()[0]['due']))
        self.assertIn('todoist_autoscheduler.autoschedule', calls[2])
        self.assertIn('--json', calls[2])
        self.assertEqual(result['scheduledCount'], 1)
        self.assertEqual(result['unscheduledCount'], 1)

    def test_cli_recurring_and_one_off_tasks_keep_their_due_metadata(self):
        recurring = self.tasks()[0]
        recurring['due']['isRecurring'] = recurring['due'].pop('is_recurring')
        one_off = {'id': 'Once', 'due': {'date': '2026-09-14', 'isRecurring': False}}
        result, calls = self.run_flow(tasks=[recurring, one_off, recurring])
        self.assertEqual(result['updatedCount'], 2)
        self.assertEqual(calls[1][-1], recurring['due'])
        self.assertEqual(calls[2], ('Once', date(2026, 9, 16), None, False, one_off['due']))

    def test_dry_run_only_reads_without_sleep_scheduler_or_writes(self):
        result, calls = self.run_flow(dry_run=True)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result['overdueCount'], 1)
        self.assertFalse(result['autoscheduled'])

    def test_malformed_response_fails_before_any_write(self):
        for tasks in [{}, self.tasks() + [{'id': 'Bad', 'due': {'date': 'not-a-date'}}],
                      self.tasks() + [{'id': '--help', 'due': {'date': '2026-09-10'}}]]:
            calls = []
            def get_tasks():
                calls.append('read tasks')
                return tasks
            with self.assertRaises(ValueError):
                overdue.roll_overdue(today=date(2026, 9, 16), config=Path('unused'),
                                     run=calls.append, get_tasks=get_tasks)
            self.assertEqual(len(calls), 1)

    def test_update_failure_does_not_continue_to_autoschedule(self):
        with self.assertRaisesRegex(RuntimeError, 'update failure'):
            self.run_flow(fail_update=True)

    def test_no_overdue_still_runs_existing_scheduler(self):
        result, calls = self.run_flow(tasks=[])
        self.assertEqual(result['updatedCount'], 0)
        self.assertTrue(result['autoscheduled'])
        self.assertEqual(len(calls), 2)

    def test_invalid_config_blocks_cli_before_task_reads(self):
        with patch.object(overdue, 'roll_overdue') as roll:
            self.assertEqual(overdue.main(['--config', '/nonexistent/config.toml', '--dry-run']), 1)
            roll.assert_not_called()
