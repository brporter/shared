from pathlib import Path
import runpy
import unittest

events = runpy.run_path(str(Path(__file__).with_name("capacity-report.py")))["events"]


def row(start, kills=0, restarts=0, container="a"):
    return {}, dict(started_ticks=start, memory_events=dict(oom_kill=kills),
                    restarts=restarts, container_id=container)


class CounterTests(unittest.TestCase):
    def test_restart_and_replacement(self):
        history = [row(100), row(100), row(200, 1, 1), row(300, container="b")]
        self.assertEqual(events(history), dict(observed_oom_kills=1, observed_restarts=1,
                                               process_changes=2))

    def test_new_container_may_already_have_restarted(self):
        history = [row(1, 3, 4), row(2, 1, 2, "b"), row(2, 2, 2, "b")]
        self.assertEqual(events(history), dict(observed_oom_kills=2, observed_restarts=2,
                                               process_changes=1))

    def test_historical_samples_without_container_ids(self):
        self.assertEqual(events([row(1, 3, 4, None), row(1, 3, 4, None)])["observed_oom_kills"], 0)
        self.assertIsNone(events([row(1)])["observed_restarts"])
