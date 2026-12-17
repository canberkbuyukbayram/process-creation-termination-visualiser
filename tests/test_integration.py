"""Integration tests across process_model and simulation, without the UI (owner: Zeynep)."""

from __future__ import annotations

import csv
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import process_model as pm  # noqa: E402

DATA = ROOT / "data"
HAS_SIMULATION = importlib.util.find_spec("simulation") is not None
SKIP_REASON = "simulation.py is not on this branch yet"
RESULT_KEYS = {  # decisions.md Section 8, analyze_results() keys
    "finished", "per_process", "avg_turnaround", "avg_waiting", "avg_response", "total_ticks", "busy_ticks",
    "cpu_utilization", "throughput", "completed", "killed", "fork_failed", "adopted", "max_depth",
    "most_children_pid", "most_children_count",
}
NEW_PROCESS = {"pid": 25, "ppid": 1, "name": "htop", "creation_time": 30, "burst_time": 2,
               "io_start": None, "io_duration": None}


@unittest.skipUnless(HAS_SIMULATION, SKIP_REASON)
class IntegrationTestCase(unittest.TestCase):
    """Base class: a manager loaded with processes.csv and a simulator bound to it."""

    def setUp(self) -> None:
        """Load the main data set and create a fresh simulator."""
        from simulation import Simulator

        self.manager = pm.ProcessManager()
        self.manager.load_processes(DATA / "processes.csv")
        self.sim = Simulator(self.manager)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)


class TestFullFlow(IntegrationTestCase):
    """Load CSV -> add process -> run -> analyze -> export log (decisions.md Section 10)."""

    def test_load_add_run_analyze_export(self) -> None:
        """The whole flow works end to end and every step's output is consistent."""
        self.assertEqual(len(self.manager.processes), 24)

        added = self.manager.add_process(NEW_PROCESS)
        self.assertEqual(added.pid, 25)
        self.assertEqual(len(self.manager.processes), 25)

        self.sim.reset()
        self.sim.run_simulation()
        self.assertTrue(self.sim.is_finished())
        new = self.manager.get_process(25)
        self.assertEqual(new.state, "Terminated")
        self.assertEqual(new.termination_reason, "completed")

        results = self.sim.analyze_results()
        self.assertEqual(set(results), RESULT_KEYS)
        self.assertTrue(results["finished"])
        self.assertEqual(results["completed"], 24)
        self.assertEqual(results["killed"] + results["fork_failed"], 0)
        self.assertGreater(results["total_ticks"], 0)
        self.assertTrue(0 < results["cpu_utilization"] <= 1)
        self.assertAlmostEqual(results["throughput"], results["completed"] / results["total_ticks"])

        log_path = Path(self.tmp.name) / "event_log.csv"
        self.sim.export_log(log_path)
        with open(log_path, newline="", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(rows[0], ["tick", "pid", "name", "from_state", "to_state", "event", "note"])
        self.assertEqual(len(rows) - 1, len(self.sim.events))

    def test_import_unseen_records_and_run(self) -> None:
        """Importing unseen_practice.csv adds 5 records and mailer (PID 27) becomes fork_failed."""
        added = self.manager.import_processes(DATA / "unseen_practice.csv")
        self.assertEqual(added, [25, 26, 27, 28, 29])

        self.sim.reset()
        self.sim.run_simulation()
        results = self.sim.analyze_results()
        self.assertEqual(self.manager.get_process(27).termination_reason, "fork_failed")
        self.assertEqual(results["fork_failed"], 1)
        self.assertEqual(results["completed"], 27)

    def test_timeline_matches_clock(self) -> None:
        """The UI reads one timeline cell per tick for every process and for the CPU."""
        self.sim.run_simulation()
        ticks = self.sim.clock
        self.assertEqual(len(self.sim.cpu_timeline), ticks)
        for pid, row in self.sim.timeline.items():
            self.assertEqual(len(row), ticks, f"timeline row of PID {pid}")


class TestEditingWhileRunning(IntegrationTestCase):
    """I8: data cannot be edited once the simulation has started."""

    def test_add_during_simulation_raises(self) -> None:
        """Adding a process after step() raises SimulationRunningError and changes nothing."""
        self.sim.step()
        self.assertTrue(self.manager.locked)
        with self.assertRaises(pm.SimulationRunningError):
            self.manager.add_process(NEW_PROCESS)
        self.assertNotIn(25, self.manager.processes)

    def test_add_allowed_again_after_reset(self) -> None:
        """After reset() the data is unlocked and the same add succeeds."""
        self.sim.step()
        self.sim.reset()
        self.assertFalse(self.manager.locked)
        self.manager.add_process(NEW_PROCESS)
        self.assertIn(25, self.manager.processes)


if __name__ == "__main__":
    unittest.main()
