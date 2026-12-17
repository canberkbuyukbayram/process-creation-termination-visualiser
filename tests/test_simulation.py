"""Tests for simulation.py: F5-F8 and I5-I7 from docs/decisions.md section 10 (owner: Beray)."""

from __future__ import annotations

import csv
import inspect
import tempfile
import unittest
from pathlib import Path

import simulation
from process_model import NOT_CREATED, ProcessManager, ProtectedProcessError
from simulation import (
    DEFAULT_IO_DURATION,
    MAX_TICKS,
    NEW,
    READY,
    RUNNING,
    TERMINATED,
    WAITING,
    InvalidTransitionError,
    Simulator,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_trace_example() -> tuple[ProcessManager, Simulator]:
    """Return a manager and simulator loaded with data/trace_example.csv."""
    manager = ProcessManager()
    manager.load_processes(DATA_DIR / "trace_example.csv")
    return manager, Simulator(manager)


def state_changes(simulator: Simulator, pid: int) -> list[tuple[int, str]]:
    """Return (tick, new state) for every state change of one process."""
    result = []
    for entry in simulator.events:
        if entry.pid == pid and entry.from_state != entry.to_state:
            result.append((entry.tick, entry.to_state))
    return result


class TestFunctional(unittest.TestCase):
    """Functional tests F5-F8."""

    def test_f5_fcfs_tie_smaller_pid_first(self) -> None:
        """F5: two processes created on the same tick run in PID order."""
        manager = ProcessManager()
        manager.add_process({"pid": 1, "ppid": 0, "name": "init", "creation_time": 0})
        manager.add_process({"pid": 3, "ppid": 1, "name": "beta", "creation_time": 1, "burst_time": 2})
        manager.add_process({"pid": 2, "ppid": 1, "name": "alpha", "creation_time": 1, "burst_time": 2})
        simulator = Simulator(manager)
        simulator.run_simulation()
        self.assertEqual(manager.get_process(2).first_run_time, 2)
        self.assertEqual(manager.get_process(3).first_run_time, 4)
        self.assertEqual(manager.get_process(2).termination_time, 4)
        self.assertEqual(manager.get_process(3).termination_time, 6)

    def test_f6_io_path(self) -> None:
        """F6: bash goes through every state, including Waiting, on the right ticks."""
        _, simulator = load_trace_example()
        simulator.run_simulation()
        expected = [
            (3, NEW), (4, READY), (7, RUNNING), (9, WAITING),
            (11, READY), (11, RUNNING), (13, TERMINATED),
        ]
        self.assertEqual(state_changes(simulator, 4), expected)

    def test_f7_parent_kill(self) -> None:
        """F7: a killed parent's living child goes to init, a not-yet-created child fails to fork."""
        manager, simulator = load_trace_example()
        for _ in range(4):
            simulator.step()  # ticks 0-3, bash (4) is New now

        simulator.terminate_process(3)  # kill login, the parent of bash
        login = manager.get_process(3)
        bash = manager.get_process(4)
        self.assertEqual(login.state, TERMINATED)
        self.assertEqual(login.termination_reason, "killed")
        self.assertEqual(login.termination_time, 4)
        self.assertEqual(bash.ppid, 1)
        self.assertEqual(bash.original_ppid, 3)

        simulator.terminate_process(4)  # kill bash before its child gcc (5) exists
        simulator.run_simulation()
        gcc = manager.get_process(5)
        self.assertEqual(gcc.state, TERMINATED)
        self.assertEqual(gcc.termination_reason, "fork_failed")
        self.assertEqual(gcc.termination_time, 6)

    def test_f8_golden_trace(self) -> None:
        """F8: trace_example.csv gives exactly the tables of decisions.md section 5."""
        manager, simulator = load_trace_example()
        simulator.run_simulation()

        self.assertEqual(simulator.cpu_timeline,
                         [None, None, 2, 2, 2, 3, 3, 4, 4, 5, 5, 4, 4, None, 5, 5, 5])

        expected = {
            # pid: (first_run, termination, turnaround, waiting, response)
            2: (2, 5, 4, 0, 1),
            3: (5, 7, 6, 3, 4),
            4: (7, 13, 10, 3, 4),
            5: (9, 17, 11, 2, 3),
        }
        results = simulator.analyze_results()
        rows = {row["pid"]: row for row in results["per_process"]}
        for pid, (first_run, end, turnaround, waiting, response) in expected.items():
            process = manager.get_process(pid)
            self.assertEqual(process.first_run_time, first_run, f"PID {pid} first run")
            self.assertEqual(process.termination_time, end, f"PID {pid} termination")
            self.assertEqual(rows[pid]["turnaround"], turnaround, f"PID {pid} turnaround")
            self.assertEqual(rows[pid]["waiting"], waiting, f"PID {pid} waiting")
            self.assertEqual(rows[pid]["response"], response, f"PID {pid} response")

        self.assertEqual(results["total_ticks"], 17)
        self.assertEqual(results["busy_ticks"], 14)
        self.assertAlmostEqual(results["cpu_utilization"], 14 / 17)
        self.assertEqual(results["completed"], 4)
        self.assertEqual(results["adopted"], 2)  # bash at tick 7, gcc at tick 13


class TestInvalidInput(unittest.TestCase):
    """Invalid input and edge case tests I5-I7."""

    def test_i5_new_to_running_is_rejected(self) -> None:
        """I5: forcing New -> Running raises InvalidTransitionError and changes nothing."""
        manager, simulator = load_trace_example()
        simulator.step()
        simulator.step()  # tick 1: logger (2) is New
        with self.assertRaises(InvalidTransitionError) as context:
            simulator.transition_process(2, RUNNING, "T2")
        self.assertIn("[T-invalid]", str(context.exception))
        self.assertEqual(manager.get_process(2).state, NEW)

    def test_i6_init_is_protected(self) -> None:
        """I6: init can be neither killed nor removed."""
        manager, simulator = load_trace_example()
        simulator.step()
        with self.assertRaises(ProtectedProcessError):
            simulator.terminate_process(1)
        self.assertEqual(manager.get_process(1).state, WAITING)
        simulator.reset()
        with self.assertRaises(ProtectedProcessError):
            manager.remove_process(1)

    def test_i7_empty_ready_queue_logs_idle(self) -> None:
        """I7: an empty Ready queue does not crash, it logs an IDLE event."""
        _, simulator = load_trace_example()
        events = simulator.step()  # tick 0: only init exists
        self.assertIn("IDLE", [entry.event for entry in events])
        self.assertIsNone(simulator.cpu_timeline[0])


class TestFormats(unittest.TestCase):
    """Data formats used by the user interface (decisions.md section 8)."""

    def test_timeline_per_pid(self) -> None:
        """timeline has one state per tick for every PID, '-' before creation."""
        _, simulator = load_trace_example()
        simulator.run_simulation()
        self.assertEqual(list(simulator.timeline), [1, 2, 3, 4, 5])
        for row in simulator.timeline.values():
            self.assertEqual(len(row), 17)
        self.assertEqual(simulator.timeline[1], [WAITING] * 17)
        self.assertEqual(simulator.timeline[4][:14], [
            "-", "-", "-", NEW, READY, READY, READY, RUNNING, RUNNING,
            WAITING, WAITING, RUNNING, RUNNING, TERMINATED,
        ])

    def test_per_process_has_times_and_reason(self) -> None:
        """per_process rows include creation, first run, termination and reason."""
        _, simulator = load_trace_example()
        simulator.run_simulation()
        row = simulator.analyze_results()["per_process"][0]
        self.assertEqual(row["pid"], 2)
        self.assertEqual(row["creation_time"], 1)
        self.assertEqual(row["first_run_time"], 2)
        self.assertEqual(row["termination_time"], 5)
        self.assertEqual(row["reason"], "completed")


class TestLimit(unittest.TestCase):
    """run_simulation stops at max_ticks and reports it."""

    def test_max_ticks_logs_limit_and_not_finished(self) -> None:
        """Reaching max_ticks logs one LIMIT event and finished is False."""
        _, simulator = load_trace_example()
        simulator.run_simulation(max_ticks=5)
        self.assertEqual(simulator.clock, 5)
        self.assertEqual(simulator.events[-1].event, "LIMIT")
        self.assertFalse(simulator.analyze_results()["finished"])
        simulator.run_simulation(max_ticks=5)  # nothing new happens
        limits = [entry for entry in simulator.events if entry.event == "LIMIT"]
        self.assertEqual(len(limits), 1)

    def test_full_run_is_finished_without_limit(self) -> None:
        """A complete run has finished True and no LIMIT event."""
        _, simulator = load_trace_example()
        simulator.run_simulation()
        self.assertTrue(simulator.analyze_results()["finished"])
        self.assertNotIn("LIMIT", [entry.event for entry in simulator.events])

    def test_default_limit_is_max_ticks(self) -> None:
        """run_simulation uses MAX_TICKS as its default limit."""
        default = inspect.signature(Simulator.run_simulation).parameters["max_ticks"].default
        self.assertEqual(default, MAX_TICKS)


class TestUserActions(unittest.TestCase):
    """User I/O request, kill in each state, queue capacity, reset and export."""

    def test_request_io_moves_running_to_waiting(self) -> None:
        """request_io sends the running process to Waiting and frees the CPU."""
        manager, simulator = load_trace_example()
        for _ in range(3):
            simulator.step()  # ticks 0-2, logger (2) is Running
        entry = simulator.request_io(2)
        logger = manager.get_process(2)
        self.assertEqual(entry.event, "T3")
        self.assertEqual(logger.state, WAITING)
        self.assertEqual(logger.io_remaining, DEFAULT_IO_DURATION)
        self.assertIsNone(simulator.running_pid)
        with self.assertRaises(InvalidTransitionError):
            simulator.request_io(3)  # login is Ready, not Running

    def test_kill_ready_process(self) -> None:
        """Killing a Ready process removes it from the Ready queue."""
        manager, simulator = load_trace_example()
        for _ in range(3):
            simulator.step()  # ticks 0-2, login (3) is Ready
        simulator.terminate_process(3)
        login = manager.get_process(3)
        self.assertEqual(login.state, TERMINATED)
        self.assertEqual(login.termination_reason, "killed")
        self.assertEqual(login.termination_time, 3)
        self.assertNotIn(3, simulator.ready_queue)

    def test_kill_waiting_process(self) -> None:
        """A killed Waiting process never returns to Ready, its child goes to init."""
        manager, simulator = load_trace_example()
        for _ in range(9):
            simulator.step()  # ticks 0-8, bash (4) is Waiting
        self.assertEqual(manager.get_process(4).state, WAITING)
        simulator.terminate_process(4)
        simulator.run_simulation()
        bash = manager.get_process(4)
        self.assertEqual(bash.termination_reason, "killed")
        self.assertEqual(bash.termination_time, 9)
        self.assertEqual(state_changes(simulator, 4)[-1], (9, TERMINATED))
        self.assertEqual(manager.get_process(5).ppid, 1)
        self.assertTrue(simulator.is_finished())

    def test_ready_queue_capacity_delays_admission(self) -> None:
        """With capacity 1, login stays New one tick longer."""
        old_capacity = simulation.READY_QUEUE_CAPACITY
        simulation.READY_QUEUE_CAPACITY = 1
        try:
            _, simulator = load_trace_example()
            simulator.run_simulation()
            self.assertEqual(state_changes(simulator, 3)[:2], [(1, NEW), (3, READY)])
        finally:
            simulation.READY_QUEUE_CAPACITY = old_capacity
        _, simulator = load_trace_example()
        simulator.run_simulation()
        self.assertEqual(state_changes(simulator, 3)[:2], [(1, NEW), (2, READY)])

    def test_reset_restores_start_state(self) -> None:
        """reset() goes back to tick 0 and a second run gives the same result."""
        manager, simulator = load_trace_example()
        simulator.run_simulation()
        first_cpu = list(simulator.cpu_timeline)
        simulator.reset()
        self.assertEqual(simulator.clock, 0)
        self.assertEqual(simulator.events, [])
        self.assertEqual(simulator.timeline, {})
        self.assertEqual(simulator.cpu_timeline, [])
        self.assertFalse(manager.locked)
        for process in manager.processes.values():
            self.assertEqual(process.state, NOT_CREATED)
        self.assertEqual(manager.get_process(4).ppid, 3)  # adopted by init, now restored
        simulator.run_simulation()
        self.assertEqual(simulator.cpu_timeline, first_cpu)

    def test_export_log_writes_csv(self) -> None:
        """export_log writes a header and one row per event."""
        _, simulator = load_trace_example()
        simulator.run_simulation()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log.csv"
            simulator.export_log(path)
            with open(path, newline="", encoding="utf-8") as handle:
                rows = list(csv.reader(handle))
        self.assertEqual(rows[0], ["tick", "pid", "name", "from_state", "to_state", "event", "note"])
        self.assertEqual(len(rows), len(simulator.events) + 1)
        self.assertEqual(rows[1], ["0", "1", "init", NOT_CREATED, WAITING, "E1",
                                   "init waits for its children"])


if __name__ == "__main__":
    unittest.main()