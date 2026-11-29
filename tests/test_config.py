from datetime import date
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from todoist_autoscheduler import autoschedule as s

REQUIRED = 'account = "user@example.com"\ntodoist_calendar = "cal@group.calendar.google.com"\ntimezone = "Europe/Berlin"\n'


class ConfigTests(unittest.TestCase):
    def setUp(self):
        # load_config writes module globals; put them back so other tests are unaffected.
        self.addCleanup(vars(s).update, {k: v for k, v in vars(s).items() if k.isupper()})
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def write(self, text):
        path = self.dir / f"config{len(list(self.dir.iterdir()))}.toml"
        path.write_text(text)
        return path

    def test_missing_file_bad_toml_missing_keys_and_bad_timezone_are_one_line_errors(self):
        cases = [(self.dir / "absent.toml", "No config file at"),
                 (self.write("account = "), "Invalid config file"),
                 (self.write('account = "user@example.com"\n'), "missing required key.*todoist_calendar, timezone"),
                 (self.write(REQUIRED.replace("Europe/Berlin", "Mars/Olympus")), "Unknown timezone")]
        for path, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(s.CommandError, message):
                s.load_config(path)

    def test_no_config_makes_the_cli_exit_1_without_a_traceback(self):
        err = io.StringIO()
        with patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_CONFIG": str(self.dir / "absent.toml")}), \
             patch("sys.stderr", err):
            self.assertEqual(s.main(["--dry-run"]), 1)
        self.assertRegex(err.getvalue(), r"^ERROR: No config file at .*absent\.toml")

    def test_config_path_precedence_is_flag_then_env_then_default(self):
        with patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_CONFIG": "/from/env.toml"}):
            self.assertEqual(s.config_path("/from/flag.toml"), Path("/from/flag.toml"))
            self.assertEqual(s.config_path(None), Path("/from/env.toml"))
        with patch.dict(os.environ):
            os.environ.pop("TODOIST_AUTOSCHEDULER_CONFIG", None)
            self.assertEqual(s.config_path(None), Path(s.DEFAULT_CONFIG_PATH).expanduser())

    def test_minimal_config_sets_account_and_leaves_the_llm_off(self):
        s.load_config(self.write(REQUIRED))
        self.assertEqual((s.ACCOUNT, s.TODOIST_CAL, str(s.TZ)),
                         ("user@example.com", "cal@group.calendar.google.com", "Europe/Berlin"))
        with patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_LLM": "1"}):
            self.assertFalse(s.llm_enabled())

    def test_personal_labels_keywords_and_tools_come_from_config(self):
        s.load_config(self.write(REQUIRED + """calendar_cli = "/opt/bin/gogcli"
[labels]
offline = ["@Workshop"]
[keywords]
offline = ["bike"]
[scheduling]
start_after_event = "gym"
[llm]
command = ["model-cli", "{prompt}"]
"""))
        task = lambda content, labels=(): s.TaskInfo("1", content, "", list(labels))  # noqa: E731
        self.assertTrue(s.heuristic_classification(task("Sand the table", ["workshop"])).needs_physical_presence)
        self.assertTrue(s.heuristic_classification(task("Fix bike chain")).needs_physical_presence)
        self.assertFalse(s.heuristic_classification(task("Read about bikepacking")).needs_physical_presence)
        self.assertEqual((s.CALENDAR_CLI, s.START_AFTER_EVENT), ("/opt/bin/gogcli", "gym"))
        with patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_LLM": "1"}):
            self.assertTrue(s.llm_enabled())

    def test_example_config_loads(self):
        s.load_config(Path(__file__).parent.parent / "config" / "example.toml")
        self.assertEqual(s.COMPLETED_ACTION, "keep")
        self.assertFalse(s.llm_enabled())


class CalendarCommandTests(unittest.TestCase):
    def read(self, stdout, calendar_id=None):
        seen = []

        def fake_run(cmd, **kwargs):
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout, "")

        command = ["events.sh", "{calendar}", "{from}", "{to}", "--as={account}"]
        with patch.object(s, "CALENDAR_EVENTS_COMMAND", command), patch.object(s, "ACCOUNT", "user@example.com"), \
             patch.object(s, "TZ", ZoneInfo("UTC")), patch.object(s, "run", side_effect=fake_run):
            return s.get_calendar_events_between(calendar_id, date(2030, 1, 6), date(2030, 1, 7)), seen[0]

    def test_custom_calendar_command_gets_the_window_and_may_print_events_items_or_a_list(self):
        event = {"summary": "Standup"}
        for stdout in ['{"events": [%s]}', '{"items": [%s]}', "[%s]"]:
            with self.subTest(stdout=stdout):
                events, cmd = self.read(stdout % json.dumps(event))
                self.assertEqual(events, [event])
        self.assertEqual(cmd, ["events.sh", "all", "2030-01-06T00:00:00+00:00", "2030-01-07T00:00:00+00:00",
                               "--as=user@example.com"])
        self.assertEqual(self.read("[]", "cal@group.calendar.google.com")[1][1], "cal@group.calendar.google.com")

    def test_custom_calendar_command_printing_no_event_list_is_an_error_not_a_free_day(self):
        for stdout in ["", "Please sign in", '{"error": "expired"}', '{"items": null}']:
            with self.subTest(stdout=stdout), self.assertRaisesRegex(s.CommandError, "did not print a JSON list"):
                self.read(stdout)


class ActiveTaskReadTests(unittest.TestCase):
    def test_active_tasks_are_read_from_every_page(self):
        pages = [{"results": [{"id": "1"}, {"id": "2"}], "next_cursor": "abc"},
                 {"results": [{"id": "3"}], "next_cursor": None}]
        seen = []

        def fake_read(request, error_prefix):
            seen.append(request.full_url)
            return json.dumps(pages[len(seen) - 1])

        with patch.object(s, "todoist_api_token", return_value="test-token"), \
             patch.object(s, "http_read", side_effect=fake_read):
            self.assertEqual([task["id"] for task in s.get_todoist_tasks()], ["1", "2", "3"])
        self.assertEqual(seen, [f"{s.TODOIST_API_BASE}/tasks?limit=200",
                                f"{s.TODOIST_API_BASE}/tasks?limit=200&cursor=abc"])

    def test_malformed_task_page_is_an_error_not_an_empty_list(self):
        for body in ["[]", "{}", '{"results": null}']:
            with self.subTest(body=body), patch.object(s, "todoist_api_token", return_value="test-token"), \
                 patch.object(s, "http_read", return_value=body), self.assertRaises(s.CommandError):
                s.get_todoist_tasks()


if __name__ == "__main__":
    unittest.main()
