"""Tick-based FCFS simulation of the process lifecycle (owner: Beray)."""

from __future__ import annotations

import csv
from collections import deque
from dataclasses import dataclass, fields

from process_model import (
    NOT_CREATED,
    ROOT_PID,
    PathLike,
    Process,
    ProcessError,
    ProcessManager,
    ProtectedProcessError,
)

# --- Tunable constants (see docs/decisions.md section 8) ---------------------
READY_QUEUE_CAPACITY: int | None = None  # None means unlimited
DEFAULT_IO_DURATION = 3
MAX_TICKS = 1000

# --- Lifecycle states --------------------------------------------------------
NEW = "New"
READY = "Ready"
RUNNING = "Running"
WAITING = "Waiting"
TERMINATED = "Terminated"

ALIVE_STATES = (NEW, READY, RUNNING, WAITING)
TIMELINE_NOT_CREATED = "-"  # timeline cell for a process that does not exist yet

# --- Valid transitions (decisions.md section 4, the single source of truth) --
TRANSITIONS: dict[str, tuple[str, ...]] = {
    NEW: (READY, TERMINATED),          # T1 admission, T6 kill
    READY: (RUNNING, TERMINATED),      # T2 dispatch, T6 kill
    RUNNING: (WAITING, TERMINATED),    # T3 I/O, T5 exit / T6 kill
    WAITING: (READY, TERMINATED),      # T4 I/O done, T6 kill
    TERMINATED: (),                    # final state
}


# --- Errors ------------------------------------------------------------------
class InvalidTransitionError(ProcessError):
    """The requested state change is not in the TRANSITIONS table."""


# --- Event log entry ---------------------------------------------------------
@dataclass
class Event:
    """One line of the event log (trace)."""

    tick: int
    pid: int | None
    name: str
    from_state: str
    to_state: str
    event: str
    note: str = ""


# --- Simulator ---------------------------------------------------------------
class Simulator:
    """Runs the single-CPU, non-preemptive FCFS simulation on a ProcessManager."""

    def __init__(self, manager: ProcessManager) -> None:
        """Keep a reference to the shared process collection and start at tick 0."""
        self.manager = manager
        self.clock: int = 0
        self.ready_queue: deque[int] = deque()
        self.running_pid: int | None = None
        self.events: list[Event] = []
        self.timeline: dict[int, list[str]] = {}
        self.cpu_timeline: list[int | None] = []
        self.reset()

    # -- setup --
    def reset(self) -> None:
        """Go back to tick 0, clear every simulation field and unlock editing."""
        self.clock = 0
        self.ready_queue.clear()
        self.running_pid = None
        self.events = []
        self.timeline = {}
        self.cpu_timeline = []
        for process in self.manager.processes.values():
            process.state = NOT_CREATED
            process.remaining_time = process.burst_time or 0
            process.cpu_used = 0
            process.io_remaining = 0
            process.io_done = False
            process.first_run_time = None
            process.waiting_time = 0
            process.termination_time = None
            process.termination_reason = None
            process.ppid = process.original_ppid
        self.manager.locked = False

    # -- small helpers --
    def _log(self, process: Process | None, from_state: str, to_state: str,
             event: str, note: str = "") -> Event:
        """Append one event to the log at the current clock and return it."""
        if process is None:
            entry = Event(self.clock, None, "", from_state, to_state, event, note)
        else:
            entry = Event(self.clock, process.pid, process.name, from_state, to_state, event, note)
        self.events.append(entry)
        return entry

    def _processes_in_state(self, state: str) -> list[Process]:
        """Return the processes in a state, ordered by creation_time, then PID."""
        result = []
        for process in self.manager.processes.values():
            if process.state == state and process.pid != ROOT_PID:
                result.append(process)
        result.sort(key=lambda p: (p.creation_time, p.pid))
        return result

    def _reparent_children(self, parent: Process) -> None:
        """Give the living children of a terminated process to init (ADOPT events)."""
        for child_pid in self.manager.get_children(parent.pid):
            child = self.manager.processes[child_pid]
            if child.state in ALIVE_STATES:
                child.ppid = ROOT_PID
                self._log(child, child.state, child.state, "ADOPT",
                          f"parent {parent.pid} terminated, new parent {ROOT_PID}")

    def _finish(self, process: Process, event: str, reason: str) -> Event:
        """Move a process to Terminated, record why and re-parent its children."""
        entry = self.transition_process(process.pid, TERMINATED, event, reason)
        process.termination_time = self.clock
        process.termination_reason = reason
        if self.running_pid == process.pid:
            self.running_pid = None
        if process.pid in self.ready_queue:
            self.ready_queue.remove(process.pid)
        self._reparent_children(process)
        return entry

    # -- core operations --
    def transition_process(self, pid: int, new_state: str, event: str, note: str = "") -> Event:
        """Check a state change against TRANSITIONS, apply it and log it."""
        process = self.manager.get_process(pid)
        if pid == ROOT_PID:
            raise ProtectedProcessError(f"The state of init (PID {ROOT_PID}) cannot be changed")
        allowed = TRANSITIONS.get(process.state, ())
        if new_state not in allowed:
            raise InvalidTransitionError(
                f"PID {pid} [T-invalid]: invalid transition {process.state} -> {new_state}")
        old_state = process.state
        process.state = new_state
        return self._log(process, old_state, new_state, event, note)

    def step(self) -> list[Event]:
        """Advance the simulation by one tick in the fixed order of decisions.md section 5."""
        if self.is_finished():
            return []
        self.manager.locked = True
        first_new_event = len(self.events)
        t = self.clock

        # 1. I/O completion (T4): finished I/O goes to the end of the Ready queue
        for process in sorted(self._processes_in_state(WAITING), key=lambda p: p.pid):
            if process.io_remaining == 0:
                self.transition_process(process.pid, READY, "T4", "I/O finished")
                self.ready_queue.append(process.pid)

        # 2. Admission (T1): processes created on an earlier tick enter the Ready queue
        for process in self._processes_in_state(NEW):
            if READY_QUEUE_CAPACITY is not None and len(self.ready_queue) >= READY_QUEUE_CAPACITY:
                break
            if process.creation_time < t:
                self.transition_process(process.pid, READY, "T1", "admitted")
                self.ready_queue.append(process.pid)

        # 3. Creation (fork): processes whose creation_time is now
        for process in self._processes_in_state(NOT_CREATED):
            if process.creation_time != t:
                continue
            parent = self.manager.processes.get(process.ppid)
            if parent is not None and parent.state == TERMINATED:
                process.state = TERMINATED
                process.termination_time = process.creation_time
                process.termination_reason = "fork_failed"
                self._log(process, NOT_CREATED, TERMINATED, "E2",
                          f"parent {process.ppid} is already terminated")
            else:
                process.state = NEW
                self._log(process, NOT_CREATED, NEW, "CREATE", f"forked by {process.ppid}")
        root = self.manager.processes.get(ROOT_PID)
        if root is not None and root.state == NOT_CREATED and root.creation_time == t:
            root.state = WAITING
            self._log(root, NOT_CREATED, WAITING, "E1", "init waits for its children")

        # 4. Dispatch (T2): an idle CPU takes the first process in the Ready queue
        if self.running_pid is None and self.ready_queue:
            pid = self.ready_queue.popleft()
            self.transition_process(pid, RUNNING, "T2", "dispatched")
            self.running_pid = pid
            process = self.manager.processes[pid]
            if process.first_run_time is None:
                process.first_run_time = t

        # 5. Execution: the CPU runs one tick, the others wait
        if self.running_pid is None:
            self._log(None, "", "", "IDLE", "CPU idle")
        else:
            running = self.manager.processes[self.running_pid]
            running.remaining_time -= 1
            running.cpu_used += 1
        for pid in self.ready_queue:
            self.manager.processes[pid].waiting_time += 1
        for process in self._processes_in_state(WAITING):
            if process.io_remaining > 0:
                process.io_remaining -= 1
        self._record_timeline()

        # 6. End-of-tick checks, recorded at time t + 1
        self.clock = t + 1
        if self.running_pid is not None:
            running = self.manager.processes[self.running_pid]
            if running.remaining_time <= 0:
                self._finish(running, "T5", "completed")
            elif (running.io_start is not None and not running.io_done
                  and running.cpu_used == running.io_start):
                self.transition_process(running.pid, WAITING, "T3", "I/O from data")
                running.io_remaining = running.io_duration
                running.io_done = True
                self.running_pid = None

        return self.events[first_new_event:]

    def _record_timeline(self) -> None:
        """Add one cell per process to timeline and the running PID to cpu_timeline."""
        for pid in sorted(self.manager.processes):
            state = self.manager.processes[pid].state
            if state == NOT_CREATED:
                state = TIMELINE_NOT_CREATED
            self.timeline.setdefault(pid, []).append(state)
        self.cpu_timeline.append(self.running_pid)

    def run_simulation(self, max_ticks: int = MAX_TICKS) -> list[Event]:
        """Call step() until every process except init is terminated (function 4)."""
        first_new_event = len(self.events)
        while not self.is_finished() and self.clock < max_ticks:
            self.step()
        if not self.is_finished():
            already_logged = (self.events and self.events[-1].event == "LIMIT"
                              and self.events[-1].tick == self.clock)
            if not already_logged:
                self._log(None, "", "", "LIMIT", f"stopped at max_ticks={max_ticks}")
        return self.events[first_new_event:]

    def is_finished(self) -> bool:
        """Return True when every process except init is terminated."""
        for process in self.manager.processes.values():
            if process.pid != ROOT_PID and process.state != TERMINATED:
                return False
        return True

    def terminate_process(self, pid: int) -> Event:
        """Kill a process on user request (T6) and re-parent its living children."""
        process = self.manager.get_process(pid)
        if pid == ROOT_PID:
            raise ProtectedProcessError(f"init (PID {ROOT_PID}) cannot be killed")
        return self._finish(process, "T6", "killed")

    def request_io(self, pid: int, duration: int = DEFAULT_IO_DURATION) -> Event:
        """Send the running process to I/O on user request (T3)."""
        if duration < 1:
            raise ProcessError(f"I/O duration must be at least 1, got {duration}")
        process = self.manager.get_process(pid)
        entry = self.transition_process(pid, WAITING, "T3", f"user I/O request ({duration} ticks)")
        process.io_remaining = duration
        self.running_pid = None
        return entry

    # -- results --
    def analyze_results(self) -> dict:
        """Compute the metrics of decisions.md section 6 (function 5)."""
        per_process = []
        killed = 0
        fork_failed = 0
        for process in self.manager.processes.values():
            if process.pid == ROOT_PID:
                continue
            if process.termination_reason == "killed":
                killed += 1
            elif process.termination_reason == "fork_failed":
                fork_failed += 1
            elif process.termination_reason == "completed":
                per_process.append({
                    "pid": process.pid,
                    "name": process.name,
                    "creation_time": process.creation_time,
                    "first_run_time": process.first_run_time,
                    "termination_time": process.termination_time,
                    "reason": process.termination_reason,
                    "turnaround": process.termination_time - process.creation_time,
                    "waiting": process.waiting_time,
                    "response": process.first_run_time - process.creation_time,
                })

        completed = len(per_process)
        total_ticks = self.clock
        busy_ticks = 0
        for pid in self.cpu_timeline:
            if pid is not None:
                busy_ticks += 1

        def average(key: str) -> float:
            """Average one metric over the completed processes."""
            if completed == 0:
                return 0.0
            return sum(row[key] for row in per_process) / completed

        adopted = 0
        for entry in self.events:
            if entry.event == "ADOPT":
                adopted += 1

        depth, busiest_pid, busiest_count = self._tree_stats()

        return {
            "finished": self.is_finished(),
            "per_process": per_process,
            "avg_turnaround": average("turnaround"),
            "avg_waiting": average("waiting"),
            "avg_response": average("response"),
            "total_ticks": total_ticks,
            "busy_ticks": busy_ticks,
            "cpu_utilization": busy_ticks / total_ticks if total_ticks else 0.0,
            "throughput": completed / total_ticks if total_ticks else 0.0,
            "completed": completed,
            "killed": killed,
            "fork_failed": fork_failed,
            "adopted": adopted,
            "max_depth": depth,
            "most_children_pid": busiest_pid,
            "most_children_count": busiest_count,
        }

    def _tree_stats(self) -> tuple[int, int | None, int]:
        """Return the deepest level (init = 0) and the process with most children, using original parents."""
        processes = self.manager.processes
        max_depth = 0
        for process in processes.values():
            depth = 0
            current = process
            while current.pid != ROOT_PID and current.original_ppid in processes:
                current = processes[current.original_ppid]
                depth += 1
            max_depth = max(max_depth, depth)

        counts: dict[int, int] = {}
        for process in processes.values():
            if process.pid != ROOT_PID:
                counts[process.original_ppid] = counts.get(process.original_ppid, 0) + 1
        busiest_pid = None
        busiest_count = 0
        for pid in sorted(counts):
            if counts[pid] > busiest_count:
                busiest_pid = pid
                busiest_count = counts[pid]
        return max_depth, busiest_pid, busiest_count

    def export_log(self, path: PathLike) -> None:
        """Write the event log to a CSV file."""
        names = [field.name for field in fields(Event)]
        try:
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(names)
                for entry in self.events:
                    writer.writerow([getattr(entry, name) for name in names])
        except OSError as exc:
            raise ProcessError(f"Cannot write '{path}': {exc}") from exc
