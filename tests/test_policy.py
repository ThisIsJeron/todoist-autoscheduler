import os
import io
from contextlib import redirect_stdout
from unittest.mock import patch
import json
import subprocess
import sys
import unittest
from types import SimpleNamespace
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from todoist_autoscheduler import autoschedule as s  # noqa: E402

TZ = ZoneInfo("America/Los_Angeles")
# The module ships without an account, calendar or timezone; tests use made-up ones.
s.ACCOUNT, s.TODOIST_CAL, s.TZ = "user@example.com", "todoist-test@group.calendar.google.com", TZ
MODEL_COMMAND = ["model-cli", "--model", "{model}", "--prompt", "{prompt}"]


def setUpModule():
    # main() loads a config file; these tests set the module's settings directly instead.
    patch.object(s, "load_config").start()
    patch.object(s, "LLM_COMMAND", MODEL_COMMAND).start()


def tearDownModule():
    patch.stopall()


def task(content, labels=None, description=""):
    return s.TaskInfo(id="1", content=content, description=description, labels=labels or [])


def calendar_event(event_id, summary, description, start_date, is_all_day, **kwargs):
    return s.TodoistEvent(
        event_id,
        summary,
        description,
        start_date,
        is_all_day,
        organizer_email=s.TODOIST_CAL,
        **kwargs,
    )


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.old_llm_env = os.environ.get("TODOIST_AUTOSCHEDULER_LLM")
        os.environ["TODOIST_AUTOSCHEDULER_LLM"] = "0"

    def tearDown(self):
        if self.old_llm_env is None:
            os.environ.pop("TODOIST_AUTOSCHEDULER_LLM", None)
        else:
            os.environ["TODOIST_AUTOSCHEDULER_LLM"] = self.old_llm_env

    def test_explicit_duration_and_label_duration(self):
        self.assertEqual(s.explicit_duration_minutes("duration: 90m"), 90)
        self.assertEqual(s.explicit_duration_minutes("do thing (2h)"), 120)
        self.assertEqual(s.duration_from_labels(["30m"]), 30)
        self.assertEqual(s.duration_from_labels(["@120m"]), 120)

    def test_bare_duration_counts_only_at_the_end_of_the_title(self):
        self.assertEqual(s.explicit_duration_minutes("Install speakers 1 hour\nnotes"), 60)
        for text in ["Pay $200 min payment", "Reply to landlord\nWait 48 hours then follow up",
                     "Buy 5 m HDMI cable", "Book flight\n2 h layover in DEN is fine"]:
            with self.subTest(text=text):
                self.assertIsNone(s.explicit_duration_minutes(text))

    def test_remote_actions_and_lookalike_words_do_not_trigger_the_physical_veto(self):
        for content in ["File tax return", "Send e-mail to landlord", "Reply to email from DMV",
                        "Schedule UPS pickup online", "Research brake pads for the car", "Buy outlet cover"]:
            with self.subTest(content=content):
                c = s.heuristic_classification(task(content))
                self.assertTrue(c.internet_capable)
                self.assertFalse(c.needs_physical_presence)
        # The physical readings of the same words still hold.
        for content in ["Return package", "Mail the rebate form", "Fix garage outlet", "Pick up brake pads"]:
            with self.subTest(content=content):
                self.assertTrue(s.heuristic_classification(task(content)).needs_physical_presence)

    def test_llm_reply_with_string_booleans_is_rejected(self):
        reply = {"estimated_minutes": 30, "internet_capable": "false", "needs_physical_presence": "false",
                 "confidence": 0.9, "reason": "stringly typed"}
        with self.assertRaises(ValueError):
            s.llm_classification(reply)
        self.assertFalse(s.llm_classification({**reply, "internet_capable": False,
                                               "needs_physical_presence": True}).internet_capable)

    def test_heuristic_offline_errand(self):
        c = s.heuristic_classification(task("Return package at UPS", ["errand"]))
        self.assertFalse(c.internet_capable)
        self.assertTrue(c.needs_physical_presence)
        self.assertTrue(s.task_needs_work_avoidance(c))

    def test_heuristic_online_task(self):
        c = s.heuristic_classification(task("Reply to landlord email"))
        self.assertTrue(c.internet_capable)
        self.assertFalse(c.needs_physical_presence)
        self.assertFalse(s.task_needs_work_avoidance(c))

    def test_return_phone_call_stays_online(self):
        c = s.heuristic_classification(task("Return phone call"))
        self.assertTrue(c.internet_capable)
        self.assertFalse(c.needs_physical_presence)

    def test_heuristic_home_repair_is_physical(self):
        c = s.heuristic_classification(task("Install outlet 1 hour"))
        self.assertFalse(c.internet_capable)
        self.assertTrue(c.needs_physical_presence)
        self.assertTrue(s.task_needs_work_avoidance(c))

    def test_offline_task_avoids_work_hours_when_finding_slot(self):
        target = date(2026, 5, 11)  # Monday
        day_end = datetime.combine(target, time(20, 0), TZ)
        work = s.weekday_work_block(target)
        self.assertIsNotNone(work)
        start = s.find_slot(datetime.combine(target, time(10, 0), TZ), 30, [work], day_end)
        self.assertEqual(start, datetime.combine(target, time(17, 0), TZ))

    def test_online_task_can_use_work_hours_when_free(self):
        target = date(2026, 5, 11)  # Monday
        day_end = datetime.combine(target, time(20, 0), TZ)
        start = s.find_slot(datetime.combine(target, time(10, 0), TZ), 30, [], day_end)
        self.assertEqual(start, datetime.combine(target, time(10, 0), TZ))

    def test_offline_task_can_use_later_after_work_window(self):
        target = date(2026, 5, 11)  # Monday
        classification = s.TaskClassification(
            estimated_minutes=30,
            internet_capable=False,
            needs_physical_presence=True,
            confidence=0.8,
            reason="Offline task.",
        )
        busy = [
            s.weekday_work_block(target),
            s.BusyBlock(
                datetime.combine(target, time(17, 0), TZ),
                datetime.combine(target, time(21, 0), TZ),
                "Evening commitment",
            ),
        ]
        start = s.find_slot(
            datetime.combine(target, time(10, 0), TZ),
            30,
            [block for block in busy if block is not None],
            s.day_end_for_task(target, classification),
        )
        self.assertEqual(start, datetime.combine(target, time(21, 0), TZ))

    def test_online_task_keeps_normal_latest_hour(self):
        target = date(2026, 5, 11)  # Monday
        classification = s.TaskClassification(
            estimated_minutes=30,
            internet_capable=True,
            needs_physical_presence=False,
            confidence=0.8,
            reason="Online task.",
        )
        self.assertEqual(s.day_end_for_task(target, classification), datetime.combine(target, time(20, 0), TZ))

    def test_today_scheduling_starts_at_current_slot(self):
        target = date(2026, 5, 26)
        now = datetime.combine(target, time(18, 3), TZ)
        start = s.scheduling_start(target, [], now=now)
        self.assertEqual(start, datetime.combine(target, time(18, 30), TZ))

    def test_future_day_scheduling_still_starts_at_earliest(self):
        target = date(2026, 5, 27)
        now = datetime.combine(date(2026, 5, 26), time(18, 3), TZ)
        start = s.scheduling_start(target, [], now=now)
        self.assertEqual(start, datetime.combine(target, time(10, 0), TZ))

    def test_evening_gym_does_not_delay_the_start_of_the_day(self):
        target = date(2026, 5, 27)
        now = datetime.combine(date(2026, 5, 26), time(18, 3), TZ)
        def gym(start, end):
            return s.BusyBlock(datetime.combine(target, time(start), TZ),
                               datetime.combine(target, time(end), TZ), "Gym")
        with redirect_stdout(io.StringIO()), patch.object(s, "START_AFTER_EVENT", "gym"):
            self.assertEqual(s.scheduling_start(target, [gym(18, 19)], now=now),
                             datetime.combine(target, time(10, 0), TZ))
            self.assertEqual(s.scheduling_start(target, [gym(10, 11)], now=now),
                             datetime.combine(target, time(11, 0), TZ))
        with redirect_stdout(io.StringIO()):  # Not configured: the event is only a busy block.
            self.assertEqual(s.scheduling_start(target, [gym(10, 11)], now=now),
                             datetime.combine(target, time(10, 0), TZ))

    def test_declined_and_working_location_events_are_not_busy(self):
        when = {"start": {"dateTime": "2026-05-27T10:00:00-07:00"}, "end": {"dateTime": "2026-05-27T11:00:00-07:00"}}
        events = [
            {"summary": "Declined", **when, "attendees": [{"self": True, "responseStatus": "declined"}]},
            {"summary": "Office", **when, "eventType": "workingLocation"},
            {"summary": "Accepted", **when, "attendees": [{"self": True, "responseStatus": "accepted"},
                                                         {"email": "x@example.com", "responseStatus": "declined"}]},
            {"summary": "Plain", **when},
        ]
        self.assertEqual([block.summary for block in s.collect_busy_blocks(events)], ["Accepted", "Plain"])

    def test_classification_label_overrides_llm(self):
        old = os.environ.get("TODOIST_AUTOSCHEDULER_LLM")
        os.environ["TODOIST_AUTOSCHEDULER_LLM"] = "0"
        try:
            c = s.classify_task(task("Buy groceries", ["internet", "60m"]), {})
        finally:
            if old is None:
                os.environ.pop("TODOIST_AUTOSCHEDULER_LLM", None)
            else:
                os.environ["TODOIST_AUTOSCHEDULER_LLM"] = old
        self.assertTrue(c.internet_capable)
        self.assertFalse(c.needs_physical_presence)
        self.assertEqual(c.estimated_minutes, 60)

    def test_explicit_duration_overrides_cached_classification(self):
        t = task("Debug scheduler 1 hour", description="Make sure explicit durations win.")
        cache = {
            s.task_cache_key(t): {
                "estimated_minutes": 30,
                "internet_capable": True,
                "needs_physical_presence": False,
                "confidence": 0.55,
                "reason": "Old cached estimate.",
                "source": "heuristic",
            }
        }

        c = s.classify_task(t, cache)

        self.assertEqual(c.estimated_minutes, 60)

    def test_classification_uses_llm_task_specific_duration(self):
        seen = {}
        original = s.call_classifier

        def fake_classifier(task_info):
            seen["task"] = task_info
            return s.TaskClassification(
                estimated_minutes=90,
                internet_capable=True,
                needs_physical_presence=False,
                confidence=0.92,
                reason="Task-specific estimate.",
                source="llm",
            )

        s.call_classifier = fake_classifier
        t = task(
            "Debug Todoist autoscheduler",
            ["computer"],
            "Investigate why task duration is not matching the task.",
        )
        cache = {}
        try:
            c = s.classify_task(t, cache)
        finally:
            s.call_classifier = original

        self.assertEqual(seen["task"].content, "Debug Todoist autoscheduler")
        self.assertEqual(seen["task"].description, "Investigate why task duration is not matching the task.")
        self.assertEqual(seen["task"].labels, ["computer"])
        self.assertEqual(c.estimated_minutes, 90)
        self.assertEqual(c.source, "llm")
        cached = cache[s.task_cache_key(t)]
        self.assertEqual(cached["model"], s.LLM_MODEL)
        self.assertEqual(cached["policy_version"], s.CLASSIFICATION_POLICY_VERSION)

    def test_classifier_command_gets_prompt_in_argv_or_stdin_and_any_reply_shape(self):
        verdict = {"estimated_minutes": 45, "internet_capable": False, "needs_physical_presence": True,
                   "confidence": 0.94, "reason": "Requires installing hardware at home."}
        enveloped = json.dumps({"outputs": [{"text": json.dumps(verdict)}]})  # OpenClaw's --json shape
        for command, stdout in [(MODEL_COMMAND, json.dumps(verdict)), (MODEL_COMMAND, enveloped),
                                (["model-cli", "--stdin"], f"Sure:\n```json\n{json.dumps(verdict)}\n```\n")]:
            seen = {}

            def fake_run(cmd, **kwargs):
                seen.update(cmd=cmd, **kwargs)
                return subprocess.CompletedProcess(cmd, 0, stdout, "")

            with self.subTest(command=command, stdout=stdout), \
                 patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_LLM": "1"}), \
                 patch.object(s, "LLM_COMMAND", command), patch.object(s, "LLM_MODEL", "some/model"), \
                 patch.object(s, "run", side_effect=fake_run):
                c = s.call_classifier(task("Shelf bracket install {model}"))
            self.assertFalse(c.internet_capable)
            self.assertTrue(c.needs_physical_presence)
            self.assertEqual((seen["check"], seen["timeout"]), (False, s.LLM_TIMEOUT_SECONDS))
            prompt = seen["cmd"][-1] if "{prompt}" in command[-1] else seen["stdin"]
            # Task text is data: a placeholder inside it is not substituted.
            self.assertEqual(json.loads(prompt.split("\n", 1)[1])["task"], "Shelf bracket install {model}")
            if command is MODEL_COMMAND:
                self.assertEqual(seen["cmd"][:3], ["model-cli", "--model", "some/model"])
                self.assertNotIn("stdin", seen)

    def test_no_classifier_command_means_no_model_call(self):
        with patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_LLM": "1"}), patch.object(s, "LLM_COMMAND", []), \
             patch.object(s, "run") as run:
            self.assertIsNone(s.call_classifier(task("Anything")))
            run.assert_not_called()

    def test_missing_program_is_a_readable_error(self):
        with self.assertRaisesRegex(s.CommandError, "'no-such-program-xyz' is not installed"):
            s.run(["no-such-program-xyz"])

    def batch_reply(self, replies):
        def fake_run(cmd, *, check=True, timeout=None):
            self.batch_calls.append((json.loads(cmd[cmd.index("--prompt") + 1].split("\n", 1)[1]), timeout))
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"outputs": [{"text": json.dumps(replies)}]}), "")
        self.batch_calls = []
        return patch.object(s, "run", side_effect=fake_run)

    def test_prewarm_classifies_uncached_tasks_in_one_call(self):
        verdict = {"estimated_minutes": 45, "internet_capable": True, "needs_physical_presence": False,
                   "confidence": 0.9, "reason": "Batch verdict."}
        tasks = [s.TaskInfo(str(n), f"Task {n}", "", []) for n in (1, 2, 3)]
        cache = {s.task_cache_key(tasks[2]): {**verdict, "source": "llm"}}
        replies = [{"id": "1", **verdict}, {"id": 2, **verdict, "estimated_minutes": 90},
                   {"id": "unknown", **verdict}]
        with patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_LLM": "1"}), self.batch_reply(replies), \
             patch.object(s, "call_classifier") as per_task:
            s.prewarm_classifications(tasks, cache)
            self.assertEqual([s.classify_task(t, cache).estimated_minutes for t in tasks], [45, 90, 45])
            per_task.assert_not_called()
        (prompt, timeout), = self.batch_calls
        self.assertEqual([entry["id"] for entry in prompt["tasks"]], ["1", "2"])
        self.assertEqual(timeout, s.LLM_TIMEOUT_SECONDS + 10)

    def test_prewarm_leaves_malformed_verdicts_for_the_per_task_call(self):
        tasks = [s.TaskInfo(str(n), f"Task {n}", "", []) for n in (1, 2)]
        good = {"id": "1", "estimated_minutes": 30, "internet_capable": True, "needs_physical_presence": False,
                "confidence": 0.9, "reason": "ok"}
        for replies, cached in [({"not": "a list"}, []), ([good, {"id": "2", "internet_capable": "yes"}], ["1"])]:
            cache = {}
            with self.subTest(replies=replies), patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_LLM": "1"}), \
                 self.batch_reply(replies), patch.object(sys, "stderr", io.StringIO()):
                s.prewarm_classifications(tasks, cache)
            self.assertEqual(sorted(entry["task_id"] for entry in cache.values()), cached)

    def test_ambiguous_task_fails_conservatively_without_sticky_cache(self):
        original = s.call_classifier
        s.call_classifier = lambda task_info: None
        cache = {}
        t = task("Shelf bracket install")
        try:
            with patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_LLM": "1"}):
                c = s.classify_task(t, cache)
            unconfigured = s.classify_task(t, cache)
        finally:
            s.call_classifier = original

        self.assertFalse(c.internet_capable)
        self.assertTrue(c.needs_physical_presence)
        self.assertEqual(c.source, "fallback")
        # With no classifier in play there is nothing to be conservative about.
        self.assertTrue(unconfigured.internet_capable)
        self.assertEqual(unconfigured.source, "heuristic")
        self.assertNotIn(s.task_cache_key(t), cache)

    def test_physical_heuristic_vetoes_optimistic_llm(self):
        original = s.call_classifier

        def fake_classifier(task_info):
            return s.TaskClassification(
                estimated_minutes=30,
                internet_capable=True,
                needs_physical_presence=False,
                confidence=0.9,
                reason="Can be done online.",
                source="llm",
            )

        s.call_classifier = fake_classifier
        cache = {}
        try:
            c = s.classify_task(task("MUST RETURN WIDGET"), cache)
        finally:
            s.call_classifier = original

        self.assertFalse(c.internet_capable)
        self.assertTrue(c.needs_physical_presence)
        self.assertIn("heuristic", c.source)
        cached = cache[s.task_cache_key(task("MUST RETURN WIDGET"))]
        self.assertFalse(cached["internet_capable"])
        self.assertTrue(cached["needs_physical_presence"])

    def test_physical_heuristic_vetoes_bad_cached_classification(self):
        t = task("MUST RETURN WIDGET")
        key = s.task_cache_key(t)
        cache = {
            key: {
                "estimated_minutes": 30,
                "internet_capable": True,
                "needs_physical_presence": False,
                "confidence": 0.9,
                "reason": "Can be done online.",
                "source": "llm",
            }
        }

        c = s.classify_task(t, cache)

        self.assertFalse(c.internet_capable)
        self.assertTrue(c.needs_physical_presence)
        self.assertFalse(cache[key]["internet_capable"])
        self.assertTrue(cache[key]["needs_physical_presence"])

    def test_generic_purchases_override_llm_assumption_of_store_visit(self):
        original = s.call_classifier

        def fake_classifier(task_info):
            return s.TaskClassification(
                estimated_minutes=30,
                internet_capable=False,
                needs_physical_presence=True,
                confidence=0.8,
                reason="Assumed a trip to a store.",
                source="llm",
            )

        s.call_classifier = fake_classifier
        try:
            for content in ["Buy better light sensor", "Buy deadbolt"]:
                with self.subTest(content=content):
                    c = s.classify_task(task(content), {})
                    self.assertTrue(c.internet_capable)
                    self.assertFalse(c.needs_physical_presence)
                    self.assertFalse(s.task_needs_work_avoidance(c))
                    self.assertIn("purchase-policy", c.source)
        finally:
            s.call_classifier = original

    def test_generic_purchase_policy_repairs_cached_offline_guess(self):
        t = task("Buy deadbolt")
        key = s.task_cache_key(t)
        cache = {
            key: {
                "estimated_minutes": 30,
                "internet_capable": False,
                "needs_physical_presence": True,
                "confidence": 0.8,
                "reason": "Assumed a trip to a store.",
                "source": "llm",
            }
        }

        c = s.classify_task(t, cache)

        self.assertTrue(c.internet_capable)
        self.assertFalse(c.needs_physical_presence)
        self.assertTrue(cache[key]["internet_capable"])
        self.assertFalse(cache[key]["needs_physical_presence"])

    def test_explicitly_place_based_purchases_stay_offline(self):
        original = s.call_classifier

        def fake_classifier(task_info):
            return s.TaskClassification(
                estimated_minutes=30,
                internet_capable=True,
                needs_physical_presence=False,
                confidence=0.8,
                reason="Assumed online ordering.",
                source="llm",
            )

        s.call_classifier = fake_classifier
        try:
            for content in [
                "Buy better light sensor at Costco",
                "Buy deadbolt at the hardware store",
                "Buy groceries",
                "Buy the deadbolt in-store",
                "Order deadbolt for pickup",
            ]:
                with self.subTest(content=content):
                    c = s.classify_task(task(content), {})
                    self.assertFalse(c.internet_capable)
                    self.assertTrue(c.needs_physical_presence)
                    self.assertTrue(s.task_needs_work_avoidance(c))
        finally:
            s.call_classifier = original

    def test_offline_label_keeps_generic_purchase_offline(self):
        c = s.classify_task(task("Buy deadbolt", ["errand"]), {})

        self.assertFalse(c.internet_capable)
        self.assertTrue(c.needs_physical_presence)

    def test_online_label_can_override_physical_heuristic(self):
        c = s.classify_task(task("MUST RETURN WIDGET", ["online"]), {})

        self.assertTrue(c.internet_capable)
        self.assertFalse(c.needs_physical_presence)

    def test_todoist_calendar_events_include_timed_and_all_day(self):
        events = s.todoist_calendar_events([
            {
                "id": "all-day",
                "summary": "Done task",
                "description": "https://app.todoist.com/app/task/taskdone",
                "start": {"date": "2026-07-17"},
            },
            {
                "id": "timed",
                "summary": "Timed task",
                "description": "https://app.todoist.com/app/task/tasktimed",
                "start": {"dateTime": "2026-07-18T15:30:00-07:00"},
            },
        ])

        self.assertEqual([event.id for event in events], ["all-day", "timed"])
        self.assertTrue(events[0].is_all_day)
        self.assertFalse(events[1].is_all_day)
        self.assertEqual(events[1].start_date, date(2026, 7, 18))

    def test_task_id_parser_accepts_exact_todoist_urls_only(self):
        self.assertEqual(
            s.extract_task_id("https://app.todoist.com/app/task/TaskId123abc"),
            "TaskId123abc",
        )
        self.assertEqual(s.extract_task_id("https://todoist.com/showTask?id=123456"), "123456")
        rejected = [
            "See https://app.todoist.com/app/task/TaskId123abc",
            "https://evil.example/app/task/TaskId123abc",
            "https://app.todoist.com.evil.example/app/task/TaskId123abc",
            "https://app.todoist.com/app/task/TaskId123abc?other=1",
            "https://todoist.com/showTask?id=123456&other=1",
        ]
        for value in rejected:
            with self.subTest(value=value):
                self.assertIsNone(s.extract_task_id(value))

    def test_owned_task_requires_matching_organizer_and_consistent_source(self):
        valid = calendar_event(
            "event1",
            "Done task",
            "https://app.todoist.com/app/task/taskdone",
            date(2026, 7, 17),
            False,
            source_title="Todoist",
            source_url="https://app.todoist.com/app/task/taskdone",
        )
        self.assertEqual(s.owned_todoist_task_id(valid), "taskdone")

        wrong_organizer = calendar_event(
            "event2",
            "Done task",
            "https://app.todoist.com/app/task/taskdone",
            date(2026, 7, 17),
            False,
        )
        wrong_organizer.organizer_email = "other@example.com"
        conflicting_source = calendar_event(
            "event3",
            "Done task",
            "https://app.todoist.com/app/task/taskdone",
            date(2026, 7, 17),
            False,
            source_title="Todoist",
            source_url="https://app.todoist.com/app/task/different",
        )
        recurring = calendar_event(
            "event4",
            "Done task",
            "https://app.todoist.com/app/task/taskdone",
            date(2026, 7, 17),
            False,
            is_recurring=True,
        )
        for event in [wrong_organizer, conflicting_source, recurring]:
            with self.subTest(event=event.id):
                self.assertIsNone(s.owned_todoist_task_id(event))

    def test_all_day_reconciliation_moves_only_timed_completed_events(self):
        completed_at = datetime(2026, 7, 17, 12, 0, tzinfo=TZ)
        completed = {
            "taskdone": s.CompletedTask("taskdone", completed_at),
            "tasktimed": s.CompletedTask("tasktimed", completed_at),
        }
        events = [
            calendar_event(
                "all-day",
                "Done task",
                "https://app.todoist.com/app/task/taskdone",
                date(2026, 7, 17),
                True,
            ),
            calendar_event(
                "timed",
                "Timed task",
                "https://app.todoist.com/app/task/tasktimed",
                date(2026, 7, 18),
                False,
            ),
            calendar_event(
                "active",
                "Active task",
                "https://app.todoist.com/app/task/taskactive",
                date(2026, 7, 18),
                False,
            ),
        ]
        moved = []
        original_move = s.move_calendar_event_to_all_day
        original_delete = s.delete_calendar_event
        s.move_calendar_event_to_all_day = lambda event, dry_run: moved.append((event.id, dry_run))
        s.delete_calendar_event = lambda event, dry_run: self.fail("all_day policy must not delete")
        try:
            result = s.reconcile_completed_calendar_events(events, completed, set(), "all_day", True)
        finally:
            s.move_calendar_event_to_all_day = original_move
            s.delete_calendar_event = original_delete

        self.assertEqual(result.completed_event_ids, {"all-day", "timed"})
        self.assertEqual(result.completed_task_ids, {"taskdone", "tasktimed"})
        self.assertEqual(result.moved_to_all_day, 1)
        self.assertEqual(result.already_all_day, 1)
        self.assertEqual(result.deleted, 0)
        self.assertEqual(moved, [("timed", True)])

    def test_delete_reconciliation_removes_timed_and_all_day_completed_events(self):
        completed_at = datetime(2026, 7, 17, 12, 0, tzinfo=TZ)
        completed = {"taskdone": s.CompletedTask("taskdone", completed_at)}
        events = [
            calendar_event(
                "timed",
                "Done task",
                "https://app.todoist.com/app/task/taskdone",
                date(2026, 7, 17),
                False,
            )
        ]
        deleted = []
        original_delete = s.delete_calendar_event
        s.delete_calendar_event = lambda event, dry_run: deleted.append((event.id, dry_run))
        try:
            result = s.reconcile_completed_calendar_events(events, completed, set(), "delete", False)
        finally:
            s.delete_calendar_event = original_delete

        self.assertEqual(result.deleted, 1)
        self.assertEqual(deleted, [("timed", False)])

    def test_reconciliation_never_title_matches_or_mutates_unidentified_events(self):
        completed_at = datetime(2026, 7, 17, 12, 0, tzinfo=TZ)
        completed = {"taskdone": s.CompletedTask("taskdone", completed_at)}
        events = [calendar_event("manual", "Same title", "", date(2026, 7, 17), False)]
        original_delete = s.delete_calendar_event
        s.delete_calendar_event = lambda event, dry_run: self.fail("unidentified event must not be deleted")
        try:
            result = s.reconcile_completed_calendar_events(events, completed, set(), "delete", False)
        finally:
            s.delete_calendar_event = original_delete

        self.assertEqual(result.completed_event_ids, set())
        self.assertEqual(result.completed_task_ids, set())
        self.assertEqual(result.deleted, 0)

    def test_reconciliation_skips_reopened_and_recurring_task_ids(self):
        completed_at = datetime(2026, 7, 17, 12, 0, tzinfo=TZ)
        completed = {
            "reopened": s.CompletedTask("reopened", completed_at),
            "recurring": s.CompletedTask("recurring", completed_at, True),
        }
        events = [
            calendar_event(
                "event-reopened",
                "Reopened task",
                "https://app.todoist.com/app/task/reopened",
                date(2026, 7, 17),
                False,
            ),
            calendar_event(
                "event-recurring",
                "Recurring task",
                "https://app.todoist.com/app/task/recurring",
                date(2026, 7, 17),
                False,
            ),
        ]
        original_delete = s.delete_calendar_event
        s.delete_calendar_event = lambda event, dry_run: self.fail("active/recurring event must not be deleted")
        try:
            result = s.reconcile_completed_calendar_events(
                events,
                completed,
                {"reopened", "recurring"},
                "delete",
                False,
            )
        finally:
            s.delete_calendar_event = original_delete

        self.assertEqual(result.completed_event_ids, set())
        self.assertEqual(result.deleted, 0)

    def test_reconciliation_aborts_before_exceeding_mutation_cap(self):
        completed_at = datetime(2026, 7, 17, 12, 0, tzinfo=TZ)
        completed = {
            "task1": s.CompletedTask("task1", completed_at),
            "task2": s.CompletedTask("task2", completed_at),
        }
        events = [
            calendar_event(
                f"event{index}",
                f"Task {index}",
                f"https://app.todoist.com/app/task/task{index}",
                date(2026, 7, 17),
                False,
            )
            for index in [1, 2]
        ]
        original_delete = s.delete_calendar_event
        s.delete_calendar_event = lambda event, dry_run: self.fail("cap must abort before any mutation")
        try:
            with self.assertRaises(s.CommandError):
                s.reconcile_completed_calendar_events(
                    events,
                    completed,
                    set(),
                    "delete",
                    False,
                    max_mutations=1,
                )
        finally:
            s.delete_calendar_event = original_delete

    def test_move_calendar_event_to_all_day_preserves_date_and_uses_exclusive_end(self):
        seen = {}
        original_run = s.run

        def fake_run(cmd, check=True):
            seen["cmd"] = cmd
            seen["check"] = check
            return SimpleNamespace(stdout="", stderr="", returncode=0)

        s.run = fake_run
        try:
            s.move_calendar_event_to_all_day(
                calendar_event(
                    "event1",
                    "Done task",
                    "https://app.todoist.com/app/task/taskdone",
                    date(2026, 7, 17),
                    False,
                ),
                False,
            )
        finally:
            s.run = original_run

        self.assertIn("--all-day", seen["cmd"])
        self.assertEqual(seen["cmd"][seen["cmd"].index("--from") + 1], "2026-07-17")
        self.assertEqual(seen["cmd"][seen["cmd"].index("--to") + 1], "2026-07-18")
        self.assertFalse(seen["check"])

    def test_completed_task_read_uses_due_date_endpoint_and_parses_completion(self):
        seen = {}
        original_urlopen = s.urllib.request.urlopen
        old_token = os.environ.get("TODOIST_API_TOKEN")
        os.environ["TODOIST_API_TOKEN"] = "test-token"

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps({
                    "items": [{
                        "id": "taskdone",
                        "completed_at": "2026-07-17T19:00:00Z",
                        "is_deleted": False,
                        "due": {"is_recurring": False},
                    }],
                    "next_cursor": None,
                }).encode("utf-8")

        def fake_urlopen(request, timeout):
            seen["url"] = request.full_url
            seen["timeout"] = timeout
            return FakeResponse()

        s.urllib.request.urlopen = fake_urlopen
        try:
            completed = s.get_completed_tasks(
                datetime(2026, 7, 17, 0, 0, tzinfo=TZ),
                datetime(2026, 7, 18, 0, 0, tzinfo=TZ),
            )
        finally:
            s.urllib.request.urlopen = original_urlopen
            if old_token is None:
                os.environ.pop("TODOIST_API_TOKEN", None)
            else:
                os.environ["TODOIST_API_TOKEN"] = old_token

        self.assertIn("/tasks/completed/by_due_date?", seen["url"])
        self.assertEqual(seen["timeout"], 20)
        self.assertEqual(set(completed), {"taskdone"})
        self.assertFalse(completed["taskdone"].is_recurring)

    def test_completed_reads_retry_same_page_and_reset_backoff_for_next_page(self):
        responses = []
        for task_id, cursor in [("first", "page2"), ("second", None)]:
            responses.append(io.BytesIO(json.dumps({"items": [{
                "id": task_id, "completed_at": "2026-07-17T19:00:00Z",
                "due": {"is_recurring": False},
            }], "next_cursor": cursor}).encode()))
        failures_and_pages = [
            s.urllib.error.HTTPError("https://api.todoist.com", 503, "Unavailable", {}, io.BytesIO(b"")),
            s.urllib.error.URLError("Connection reset"), responses[0],
            TimeoutError("Read timed out"), responses[1],
        ]
        with patch.object(s, "todoist_api_token", return_value="test-token"), \
             patch.object(s.urllib.request, "urlopen", side_effect=failures_and_pages) as request, \
             patch.object(s, "sleep") as sleep:
            completed = s.get_completed_tasks(
                datetime(2026, 7, 17, tzinfo=TZ), datetime(2026, 7, 18, tzinfo=TZ))
        self.assertEqual(set(completed), {"first", "second"})
        urls = [call.args[0].full_url for call in request.call_args_list]
        self.assertEqual(urls[:3], [urls[0]] * 3)
        self.assertEqual(urls[3:], [urls[3]] * 2)
        self.assertNotIn("cursor=", urls[0])
        self.assertIn("cursor=page2", urls[3])
        self.assertTrue(all(call.args[0].get_method() == "GET" for call in request.call_args_list))
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2, 1])

    def test_completed_read_retry_exhaustion_stops_before_calendar_or_task_changes(self):
        failures = [s.urllib.error.HTTPError(
            "https://api.todoist.com", 503, "Unavailable", {}, io.BytesIO(b"upstream unavailable"))
            for _ in range(3)]
        with patch.object(s, "todoist_api_token", return_value="test-token"), \
             patch.object(s, "get_todoist_tasks", return_value=[]), \
             patch.object(s.urllib.request, "urlopen", side_effect=failures) as request, \
             patch.object(s, "sleep") as sleep, \
             patch.object(s, "get_calendar_events_between") as calendar, \
             patch.object(s, "schedule_day") as schedule:
            output = io.StringIO()
            with redirect_stdout(output), patch.object(sys, "stderr", io.StringIO()):
                self.assertEqual(s.main(["--json"]), 1)
            report = json.loads(output.getvalue())
            self.assertFalse(report["ok"])
            self.assertIn("HTTP 503 upstream unavailable", report["error"])
            self.assertEqual(request.call_count, 3)
            self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2])
            calendar.assert_not_called()
            schedule.assert_not_called()

    def test_completed_read_does_not_retry_other_http_errors_or_invalid_responses(self):
        outcomes = [s.urllib.error.HTTPError("https://api.todoist.com", code, "Rejected", {}, io.BytesIO(b""))
                    for code in (400, 401, 403, 404, 429, 501)]
        outcomes.extend([io.BytesIO(b"not json"), io.BytesIO(b'{"items": null}')])
        for outcome in outcomes:
            with self.subTest(outcome=outcome), \
                 patch.object(s, "todoist_api_token", return_value="test-token"), \
                 patch.object(s.urllib.request, "urlopen", side_effect=[outcome]) as request, \
                 patch.object(s, "sleep") as sleep:
                with self.assertRaises(s.CommandError):
                    s.get_completed_tasks(
                        datetime(2026, 7, 17, tzinfo=TZ), datetime(2026, 7, 18, tzinfo=TZ))
                self.assertEqual(request.call_count, 1)
                sleep.assert_not_called()

    def test_update_task_due_preserves_recurrence_and_native_duration(self):
        seen = {}
        def fake_urlopen(request, timeout):
            seen["url"] = request.full_url
            seen["method"] = request.get_method()
            seen["timeout"] = timeout
            command = json.loads(s.urllib.parse.parse_qs(request.data.decode())["commands"][0])[0]
            seen["command"] = command
            return io.BytesIO(json.dumps({"sync_status": {command["uuid"]: "ok"}}).encode())

        start = datetime(2026, 6, 14, 13, 30, tzinfo=TZ)
        cases = [
            ({"date": "2026-06-13", "string": "yesterday", "isRecurring": False},
             start, 60, "2026-06-14T13:30:00"),
            ({"isRecurring": True, "string": "every 2 weeks", "lang": "en", "timezone": None},
             start, 30, "2026-06-14T13:30:00"),
            ({"is_recurring": True, "string": "every! 2 weeks", "lang": "en", "timezone": None},
             start.date(), None, "2026-06-14"),
            ({"isRecurring": True, "string": "cada 2 semanas", "lang": "es", "timezone": "America/New_York"},
             start, 45, "2026-06-14T20:30:00Z"),
        ]
        for due, when, duration, expected_date in cases:
            with self.subTest(due=due), patch.object(s, "todoist_api_token", return_value="test-token"), \
                 patch.object(s.urllib.request, "urlopen", side_effect=fake_urlopen):
                original_due = dict(due)
                s.update_task_due("task123", when, duration, False, due)
                expected_due = {"date": expected_date, "timezone": due.get("timezone")}
                if due.get("isRecurring") or due.get("is_recurring"):
                    expected_due.update(string=due["string"], lang=due["lang"], is_recurring=True)
                expected = {"id": "task123", "due": expected_due}
                if duration is not None:
                    expected["duration"] = {"amount": duration, "unit": "minute"}
                self.assertEqual(seen["command"]["type"], "item_update")
                self.assertEqual(seen["command"]["args"], expected)
                self.assertEqual(due, original_due)
        self.assertEqual(seen["url"], "https://api.todoist.com/api/v1/sync")
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["timeout"], 20)

    def test_update_rejects_failed_or_missing_sync_acknowledgement(self):
        for response in [b'{"sync_status":{"command-id":{"error_code":15}}}', b'{}', b'not json']:
            with self.subTest(response=response), \
                 patch.object(s.uuid, "uuid4", return_value="command-id"), \
                 patch.object(s, "todoist_api_token", return_value="test-token"), \
                 patch.object(s.urllib.request, "urlopen", return_value=io.BytesIO(response)):
                with self.assertRaises(s.CommandError):
                    s.update_task_due("task123", date(2026, 6, 14), None, False, {})

    def test_update_retries_transient_failures_with_the_same_command_uuid(self):
        outcomes = [
            s.urllib.error.HTTPError("https://api.todoist.com", 502, "Bad Gateway", {}, io.BytesIO(b"")),
            TimeoutError("Read timed out"),
            io.BytesIO(b'{"sync_status":{"command-id":"ok"}}'),
        ]
        with patch.object(s.uuid, "uuid4", return_value="command-id"), \
             patch.object(s, "todoist_api_token", return_value="test-token"), \
             patch.object(s.urllib.request, "urlopen", side_effect=outcomes) as request, \
             patch.object(s, "sleep") as sleep:
            s.update_task_due("task123", date(2026, 6, 14), None, False, {})
        bodies = [call.args[0].data for call in request.call_args_list]
        self.assertEqual(len(bodies), 3)
        self.assertEqual(len(set(bodies)), 1)
        self.assertIn(b"command-id", bodies[0])
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2])

    def test_recurring_dry_run_and_missing_rule_do_not_write(self):
        due = {"isRecurring": True, "string": "every 2 weeks", "lang": "en"}
        with patch.object(s.urllib.request, "urlopen") as request, redirect_stdout(io.StringIO()) as output:
            s.update_task_due("task123", date(2026, 6, 14), None, True, due)
            self.assertIn('"string": "every 2 weeks"', output.getvalue())
            for flag in ("isRecurring", "is_recurring"):
                with self.assertRaisesRegex(s.CommandError, "no recurrence rule"):
                    s.update_task_due("task123", date(2026, 6, 14), None, False, {flag: True})
            request.assert_not_called()


class SchedulingSourceTests(unittest.TestCase):
    target = date(2030, 1, 6)  # Sunday; independent of the current clock/work hours.

    def raw_task(self, task_id, due=None, **extra):
        return {"id": task_id, "content": task_id, "labels": ["online", "30m"],
                "due": due or {"date": self.target.isoformat()}, **extra}

    def schedule(self, tasks, update, events=None, now=None):
        with patch.object(s, "get_calendar_events", return_value=events or []), \
             patch.object(s, "update_task_due", side_effect=update), \
             patch.dict(os.environ, {"TODOIST_AUTOSCHEDULER_LLM": "0"}):
            self.placed, self.unplaced = s.schedule_day(self.target, tasks, False, {}, now=now)
        # (scheduled, eligible) keeps the count assertions below readable.
        return len(self.placed), len(self.placed) + len(self.unplaced)

    def test_missing_mirrors_schedule_once_and_preserve_explicit_skips(self):
        tasks = [self.raw_task("eligible"),
                 self.raw_task("manual", labels=["manual"]),
                 self.raw_task("undated", due={"date": ""}),
                 self.raw_task("future", due={"date": "2030-01-07"}),
                 self.raw_task("Gym tomorrow", due={"date": "2030-01-07T10:00:00"}),
                 self.raw_task("done", checked=True), self.raw_task("deleted", isDeleted=True)]
        updates = []
        self.assertEqual(self.schedule(tasks, lambda *args, **_: updates.append(args)), (1, 1))
        self.assertEqual([args[0] for args in updates], ["eligible"])

    def test_scheduler_passes_recurring_rule_to_update(self):
        due = {"date": self.target.isoformat(), "isRecurring": True,
               "string": "every 2 weeks", "lang": "en", "timezone": None}
        updates = []
        self.assertEqual(self.schedule([self.raw_task("invoice", due=due)],
                                      lambda *args, **_: updates.append(args)), (1, 1))
        self.assertEqual(updates, [("invoice", datetime(2030, 1, 6, 10, tzinfo=TZ), 30, False, due)])

    def test_evening_chore_does_not_hide_free_daytime_slots(self):
        self.target = date(2030, 1, 7)  # Monday; offline tasks must avoid work hours.
        tasks = [self.raw_task("signup"),
                 self.raw_task("paperwork", labels=["online", "60m"]),
                 self.raw_task("chore", labels=["offline", "180m"])]
        updates = []
        self.assertEqual(self.schedule(tasks, lambda *args, **_: updates.append(args)), (3, 3))
        # Longest task stays first, but its evening slot must not advance other
        # tasks past their 20:00 cutoff or leave the morning unused.
        self.assertEqual([(task_id, start, duration) for task_id, start, duration, _, _ in updates], [
            ("chore", datetime(2030, 1, 7, 17, tzinfo=TZ), 180),
            ("paperwork", datetime(2030, 1, 7, 10, tzinfo=TZ), 60),
            ("signup", datetime(2030, 1, 7, 11, tzinfo=TZ), 30),
        ])

    def test_stale_all_day_mirror_does_not_reschedule_timed_task_or_overlap_it(self):
        for due in ({"date": "2030-01-06T10:00:00"},
                    {"date": "2030-01-06", "datetime": "2030-01-06T18:00:00Z"},
                    {"date": "2030-01-06T13:00:00", "timezone": "America/New_York"}):
            with self.subTest(due=due):
                tasks = [self.raw_task("timed", due=due, duration={"amount": 60, "unit": "minute"}),
                         self.raw_task("new")]
                updates = []
                def update(task_id, start, duration, dry_run, due, labels=None):
                    updates.append((task_id, start))
                    tasks[1]["due"] = {"date": start.isoformat()}
                stale = [{"id": "stale", "summary": "timed", "start": {"date": "2030-01-06"},
                          "end": {"date": "2030-01-07"}, "description": "https://app.todoist.com/app/task/timed"}]
                self.assertEqual(self.schedule(tasks, update, stale), (1, 1))
                self.assertEqual(updates, [("new", datetime(2030, 1, 6, 11, tzinfo=TZ))])
                self.assertEqual(self.schedule(tasks, update, stale), (0, 0))
                self.assertEqual(len(updates), 1)

    def test_full_calendar_reports_unscheduled_without_writes(self):
        busy = [{"summary": "Busy", "start": {"dateTime": "2030-01-06T09:00:00-08:00"},
                 "end": {"dateTime": "2030-01-06T23:00:00-08:00"}}]
        with patch.object(s, "update_task_due") as update:
            self.assertEqual(self.schedule([self.raw_task("new")], update, busy), (0, 1))
            update.assert_not_called()
        self.assertEqual(self.unplaced, [{"id": "new", "content": "new", "date": "2030-01-06",
                                          "minutes": 30, "reason": "no free 30m block"}])

    def test_urgent_short_task_gets_the_last_slot_over_a_longer_low_priority_one(self):
        # Only 19:00-20:00 is free: the 60m p4 would take it all under longest-first.
        busy = [{"summary": "Busy", "start": {"dateTime": "2030-01-06T09:00:00-08:00"},
                 "end": {"dateTime": "2030-01-06T19:00:00-08:00"}}]
        tasks = [self.raw_task("long p4", labels=["online", "60m"], priority=1),
                 self.raw_task("short p1", priority=4)]
        self.assertEqual(self.schedule(tasks, lambda *args, **_: None, busy), (1, 2))
        self.assertEqual([record["id"] for record in self.placed], ["short p1"])
        self.assertEqual([record["id"] for record in self.unplaced], ["long p4"])

    def test_failed_write_is_reported_and_does_not_stop_later_tasks(self):
        def update(task_id, *args, **_):
            if task_id == "a":
                raise s.CommandError("Failed to update task a: HTTP 502")
        with patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(self.schedule([self.raw_task("a"), self.raw_task("b")], update), (1, 2))
        self.assertEqual([(r["id"], r["reason"], r["failed"]) for r in self.unplaced],
                         [("a", "Failed to update task a: HTTP 502", True)])
        # The failed task's slot stays reserved in case the write actually landed.
        self.assertEqual([(r["id"], r["start"]) for r in self.placed], [("b", "2030-01-06T10:30:00-08:00")])

    def test_failed_write_exits_nonzero_and_aborted_run_still_saves_cache(self):
        failed = ([], [{"id": "a", "failed": True}])
        for outcome in [[failed], [s.CommandError("calendar read failed")]]:
            output = io.StringIO()
            with self.subTest(outcome=outcome), \
                 patch.object(s, "get_todoist_tasks", return_value=[]), \
                 patch.object(s, "reconcile_recent_completed_tasks",
                              return_value=(set(), s.ReconciliationResult())), \
                 patch.object(s, "load_classification_cache", return_value={"key": {}}), \
                 patch.object(s, "schedule_day", side_effect=outcome), \
                 patch.object(s, "save_classification_cache") as save, \
                 patch.object(sys, "stderr", io.StringIO()), redirect_stdout(output):
                self.assertEqual(s.main(["--json", "--lookahead-days", "1"]), 1)
                save.assert_called_once_with({"key": {}})
            self.assertFalse(json.loads(output.getvalue())["ok"])

    def placed_task(self, start="2030-01-06T10:00:00", tagged=True, minutes=30):
        labels = ["online", "30m"] + ([s.AUTOSCHEDULED_LABEL] if tagged else [])
        return self.raw_task("T", due={"date": start}, labels=labels,
                             duration={"amount": minutes, "unit": "minute"})

    def event(self, summary, start, end, **extra):
        return {"summary": summary, "start": {"dateTime": f"2030-01-06T{start}:00-08:00"},
                "end": {"dateTime": f"2030-01-06T{end}:00-08:00"}, **extra}

    def test_first_placement_tags_the_task_and_keeps_its_labels(self):
        calls = []
        self.schedule([self.raw_task("new")], lambda *args, **kwargs: calls.append(kwargs))
        self.assertEqual(calls, [{"labels": ["online", "30m", "autoscheduled"]}])
        tagged = s.TaskInfo("1", "x", "", ["online", "autoscheduled"])
        self.assertEqual(s.task_cache_key(tagged), s.task_cache_key(s.TaskInfo("1", "x", "", ["online"])))

    def test_tagged_task_under_a_new_meeting_is_placed_again(self):
        meeting = self.event("Standup", "10:00", "11:00")
        calls = []
        self.assertEqual(self.schedule([self.placed_task(minutes=60)],
                                       lambda *args, **kwargs: calls.append((args[:3], kwargs)), [meeting]), (1, 1))
        # Moved past the meeting, keeping its current 60m length; already tagged, so labels are untouched.
        self.assertEqual(calls, [(("T", datetime(2030, 1, 6, 11, tzinfo=TZ), 60), {"labels": None})])
        self.assertTrue(self.placed[0]["reflowed"])

    def test_untagged_or_unconflicted_timed_tasks_are_never_moved(self):
        meeting = self.event("Standup", "10:00", "11:00")
        own_mirror = self.event("T", "10:00", "10:30", organizer={"email": s.TODOIST_CAL},
                                description="https://app.todoist.com/app/task/T")
        mirror_without_metadata = self.event("T", "10:00", "10:30", description="notes")
        other_task_mirror = self.event("Other", "10:00", "10:30", organizer={"email": s.TODOIST_CAL})
        for tasks, events in [([self.placed_task(tagged=False)], [meeting]),
                              ([self.placed_task()], [own_mirror]),
                              ([self.placed_task()], [mirror_without_metadata]),
                              ([self.placed_task()], [other_task_mirror]),
                              ([self.raw_task("pinned", labels=["manual", "autoscheduled"],
                                              due={"date": "2030-01-06T10:00:00"})], [meeting])]:
            with self.subTest(events=events), patch.object(s, "update_task_due") as update:
                self.assertEqual(self.schedule(tasks, update, events), (0, 0))
                update.assert_not_called()

    def test_missed_slot_today_is_placed_again_but_a_running_one_is_left_alone(self):
        now = datetime(2030, 1, 6, 15, 10, tzinfo=TZ)
        calls = []
        self.assertEqual(self.schedule([self.placed_task("2030-01-06T10:00:00")],
                                       lambda *args, **_: calls.append(args[:2]), now=now), (1, 1))
        self.assertEqual(calls, [("T", datetime(2030, 1, 6, 15, 30, tzinfo=TZ))])
        with patch.object(s, "update_task_due") as update:
            self.assertEqual(self.schedule([self.placed_task("2030-01-06T15:00:00")], update, now=now), (0, 0))
            update.assert_not_called()

    def test_task_that_cannot_be_moved_keeps_its_slot_reserved(self):
        events = [self.event("Standup", "10:00", "10:30"), self.event("Busy", "11:00", "23:00")]
        calls = []
        tasks = [self.placed_task(minutes=60), self.raw_task("new")]
        self.assertEqual(self.schedule(tasks, lambda *args, **_: calls.append(args[0]), events), (0, 2))
        self.assertEqual(calls, [])

    def test_report_records_say_what_was_placed_when_and_why(self):
        self.assertEqual(self.schedule([self.raw_task("new")], lambda *args, **_: None), (1, 1))
        self.assertEqual(self.placed, [{
            "id": "new", "content": "new", "date": "2030-01-06", "minutes": 30,
            "start": "2030-01-06T10:00:00-08:00", "end": "2030-01-06T10:30:00-08:00",
            "policy": "online/work-hours-ok", "source": "heuristic"}])

    def test_json_counts_and_dry_run_do_not_write_cache_or_tasks(self):
        output = io.StringIO()
        with patch.object(s, "get_todoist_tasks", return_value=[]), \
             patch.object(s, "reconcile_recent_completed_tasks", return_value=(set(), s.ReconciliationResult())), \
             patch.object(s, "load_classification_cache", return_value={}), \
             patch.object(s, "schedule_day",
                          side_effect=[([{"id": "a"}, {"id": "b"}], [{"id": "c"}]), ([], [])]) as schedule, \
             patch.object(s, "save_classification_cache") as save, redirect_stdout(output):
            self.assertEqual(s.main(["--json", "--dry-run", "--lookahead-days", "2"]), 0)
            save.assert_not_called()
            self.assertTrue(all(call.args[2] for call in schedule.call_args_list))
        self.assertEqual(json.loads(output.getvalue()), {
            "ok": True, "dryRun": True, "scheduledCount": 2, "unscheduledCount": 1,
            "scheduled": [{"id": "a"}, {"id": "b"}], "unscheduled": [{"id": "c"}]})


if __name__ == "__main__":
    unittest.main()
