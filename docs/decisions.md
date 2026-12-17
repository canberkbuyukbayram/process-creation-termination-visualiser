# Process Simulator – Team Decisions

Last updated: 16 November 2026 · Prepared by: Canberk

This document collects all of the project's design decisions and their rationale in one place. Everyone should read it before starting to code. The sources are the instructor's *Operating Systems Project Guidelines* document and the team's *Team Brief*. When the two conflict, the instructor's document takes precedence.

## Decisions at a glance

| Topic | Decision | Short rationale |
| --- | --- | --- |
| Scenario | The process tree of a university lab computer from boot to logout | Realistic, the tree structure is natural, orphan cases arise on their own |
| CSV row | Each row is a process creation event (`fork`) | Easy to add the 5 new records the instructor will give |
| CSV columns | `pid, ppid, name, creation_time, burst_time, io_start, io_duration` | `burst_time` determines the end, the I/O fields determine Waiting |
| Time | Integer ticks (0, 1, 2 …) | Easy manual trace, the same result on every run |
| Root | PID 1 = `init`, PPID 0, exists at tick 0 | As in Linux, the root of the tree is fixed |
| States | New, Ready, Running, Waiting, Terminated | The textbook 5-state model |
| Scheduling | Single CPU, FCFS, non-preemptive | Simple, deterministic, traceable by hand |
| Ties | Among processes entering the queue at the same time, smaller PID first | Determinism requirement |
| When a parent dies | Children are attached to `init` (re-parenting) | Linux behaviour, shows the orphan concept |
| Fork from a dead parent | Creation fails (`fork_failed`) | A dead process cannot fork |
| Data editing | Only before the simulation starts (tick 0) or after Reset | No inconsistent state arises |
| Invalid file | Rejected entirely, all errors are shown with line numbers | No wrong results from partial data |
| Technology | Python 3.10+, standard library only (tkinter, csv, unittest) | Nobody has to install packages |
| Version tracking | Shared GitHub repository, dated commits | "Dated checkpoints" are worth 10 points |

The sections below give the details of each decision. The person writing their own part should treat the relevant section as a contract. Anyone who wants to change it should write to the group first.

## 1. Scenario, problem, objectives, scope

**Scenario:** A shared lab computer at a university boots up. `init` starts the system services (logger, cron, sshd). A student logs in, opens a terminal, compiles code, runs a program and opens a browser. A teaching assistant connects remotely over SSH. Some processes finish their work, some are killed by the user. `init` adopts the children whose parent dies.

**Rationale:** In this scenario the parent-child tree naturally grows 3–4 levels deep. Processes waiting for I/O (browser, compiler), long jobs (backup) and the orphan case (a job left running in the background when the student closes the terminal) arise on their own. It meets the instructor's "realistic case study" requirement.

**Problem:** Students learn the process life cycle, the parent-child relationship and what orphan processes are abstractly, from the textbook. Observing these step by step on a real system is hard, because the operations happen within milliseconds and invisibly.

**Objectives:**

1. Make process creation (fork) and termination observable tick by tick.
2. Implement the 5-state life cycle and the valid transitions.
3. Show orphans being attached to `init` when their parent terminates.
4. Interpret the results with measurements such as turnaround, waiting and response time.
5. Make every result verifiable with a manual trace.

**In scope:** Process creation, 5 states, single CPU with FCFS, at most one I/O per process, user kill, re-parenting, event log, tree and timeline views.

**Out of scope (deliberate simplifications):** Real processes, memory management, multiple CPUs, preemption and round-robin, the zombie state (we assume the parent reaps immediately), signals, process priorities. Also, services (such as `sshd`, `cron`) actually run continuously, whereas in this model they terminate when their `burst_time` ends and their children become orphans. We will write these in the proposal as "simplifying assumptions".

## 2. Data model and CSV format

There is a single entity: **Process**. Some of the fields are read from the CSV, others are filled in by the simulation while it runs. In the code, the field names will be written exactly as below.

### Fields from the CSV

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `pid` | int | Yes | Unique process identifier, 1 or greater |
| `ppid` | int | Yes | The parent's PID. 0 only for `init` |
| `name` | str | Yes | Process name, e.g. `bash`, `gcc` |
| `creation_time` | int (tick) | Yes | The tick at which the process is forked |
| `burst_time` | int (tick) | Yes (except `init`) | Total CPU time needed to finish |
| `io_start` | int (tick) | No | After how many ticks of CPU use it goes to I/O |
| `io_duration` | int (tick) | No | How many ticks the I/O lasts |

### Fields filled in by the simulation (not in the CSV)

| Field | Type | Initial value | Meaning |
| --- | --- | --- | --- |
| `state` | str | `"NotCreated"` | Life cycle state (Section 4) |
| `remaining_time` | int | `burst_time` | Remaining CPU time |
| `cpu_used` | int | 0 | CPU time used |
| `io_remaining` | int | 0 | Time remaining in Waiting |
| `io_done` | bool | False | Whether it has done its I/O |
| `first_run_time` | int or None | None | The tick at which it first became Running |
| `waiting_time` | int | 0 | Total time spent in the Ready queue |
| `termination_time` | int or None | None | The tick at which it became Terminated |
| `termination_reason` | str or None | None | `completed`, `killed`, `fork_failed` |
| `original_ppid` | int | `ppid` | The parent before re-parenting (for display) |

`NotCreated` is an internal marker indicating that the process's `creation_time` has not been reached yet. It does not count as a life cycle state and is shown as "–" in the UI.

### Why these fields?

- **`burst_time`:** Needed to determine when the process will finish. The instructor's error scenarios mention "invalid burst time", so this field is expected.
- **`io_start` and `io_duration`:** The instructor's Processes question asks for the New → Ready → Running → **Waiting** transition. When I/O is defined in the data, the Waiting state appears automatically and deterministically in the manual trace.
- **`io_start` is counted in CPU usage, not in clock time.** No matter how long the process waits in the queue, it does its I/O at the same point. This makes manual calculation easier.
- **At most one I/O per process:** The model stays simple and it is enough to show the Waiting state.

### CSV format

UTF-8, comma-separated, the first row is the header. Empty I/O fields are left empty. Row order does not matter; during loading, rows are sorted by `creation_time` and then by `pid`.

```csv
pid,ppid,name,creation_time,burst_time,io_start,io_duration
1,0,init,0,,,
2,1,logger,1,3,,
3,1,login,1,2,,
4,3,bash,3,4,2,2
5,4,gcc,6,5,2,3
```

## 3. Validation rules and error behaviour

Each rule has a code (V1–V11). The error message states this code, the line number and the problem, for example `Line 7 [V4]: duplicate PID 12`. The tests and the proposal also refer to these codes.

| Code | Rule | Why |
| --- | --- | --- |
| V1 | The header row must contain exactly the 7 columns, order does not matter | If the wrong file is loaded, it is noticed immediately |
| V2 | `pid`, `ppid`, `name`, `creation_time` cannot be empty. `burst_time` can be empty only for `init` | A process cannot be defined without these |
| V3 | Numeric fields must be integers (`3.5`, `abc` are rejected) | Time is in ticks, no fractions |
| V4 | `pid` ≥ 1 and unique | Two processes cannot have the same identifier |
| V5 | There must be exactly one root: `pid` 1, `ppid` 0, `creation_time` 0, named `init`. In the `init` row, `burst_time`, `io_start` and `io_duration` must be empty | The tree has a single root, and the re-parenting target is fixed. `init` does not use the CPU (E1) |
| V6 | `ppid` must be an existing process (in the file or in the loaded data) and `pid` ≠ `ppid` | There cannot be a child without a parent |
| V7 | The parent's `creation_time` must be strictly smaller than the child's | A child cannot be born before its parent. This rule also automatically prevents cycles (A→B→A) |
| V8 | `burst_time` between 1 and `MAX_BURST` (20) | The instructor's "invalid burst time" scenario: 0, negative and very large values are rejected |
| V9 | `io_start` and `io_duration` are either both empty or both filled | A half-defined I/O is meaningless |
| V10 | `1 ≤ io_start < burst_time` and `1 ≤ io_duration ≤ MAX_IO` (10) | I/O must happen after the process starts running and before it finishes |
| V11 | `name` is 1–30 characters, contains no comma, leading and trailing spaces are removed | The table and the CSV are not broken |

### Error behaviour

- **File loading and import work "all or nothing".** If a single row is invalid, no record is added, and all errors are shown in a single list. *Why:* With partially loaded data the simulation gives wrong but plausible-looking results, which would be the worst case in the demo. Showing them all at once also speeds up fixing.
- **Manual add and update go through the same rules.** The UI does not write its own checks; it calls the `process_model` functions.
- **Errors without a line number:** An error in manual add/update input is written as `Input [Vx]: ...`, a rule that the change breaks in another process as `PID n [Vx]: ...` (e.g. `PID 4 [V7]`), and an error concerning the whole file as `File [Vx]: ...` (e.g. `File [V5]: no root process`).
- **An unreadable file** (missing, no permission, not UTF-8) is not a rule violation. A `ProcessError` without a code is raised.
- **Data can be edited only before the simulation starts** (tick 0, or after Reset). If add, update or remove is attempted during the simulation, `SimulationRunningError` is raised. *Why:* Changing the `burst_time` of a running process creates inconsistent states. For the instructor's "add a new process and observe it" question, add, Reset, Run is enough.
- **`update_process` cannot change the PID.** The PID is the identity. Anyone who wants to change it deletes and re-adds the process.
- **`remove_process` cannot delete the root (`init`).** The children of the deleted process are attached to `init`, which is the same as the termination policy. The children's `creation_time` rule (V7) is not broken, because `init` exists at tick 0.

## 4. States and transition table

There are five states: **New, Ready, Running, Waiting, Terminated**. Only the 6 transitions below are valid; the others raise `InvalidTransitionError`. Terminated is the final state; there is no exit from it.

```mermaid
stateDiagram-v2
    [*] --> New : fork (creation_time)
    New --> Ready : T1 admission
    Ready --> Running : T2 dispatch
    Running --> Waiting : T3 I/O isteği
    Waiting --> Ready : T4 I/O bitti
    Running --> Terminated : T5 exit
    New --> Terminated : T6 kill
    Ready --> Terminated : T6 kill
    Running --> Terminated : T6 kill
    Waiting --> Terminated : T6 kill
    Terminated --> [*]
```

T6 (kill) is a user action; the others are automatic transitions. There is no arrow from Running to Ready, because FCFS is non-preemptive.

| Code | Transition | Triggered by | When |
| --- | --- | --- | --- |
| T1 | New → Ready | Automatic (admission) | At the start of the tick after creation, if there is room in the Ready queue |
| T2 | Ready → Running | Automatic (dispatch) | If the CPU is free, the process at the head of the queue |
| T3 | Running → Waiting | Automatic or user | When `cpu_used == io_start`, or when the user presses the "I/O request" button |
| T4 | Waiting → Ready | Automatic | When `io_remaining` reaches 0, at the start of the next tick |
| T5 | Running → Terminated | Automatic (exit) | When `remaining_time` reaches 0 |
| T6 | New / Ready / Running / Waiting → Terminated | User (kill) | When the user presses the "Kill" button |

**Transitions deliberately left out:**

- **No Running → Ready.** Because FCFS is non-preemptive, the CPU is not forcibly taken from a process. It is released only by I/O, termination or kill.
- **No New → Running, Waiting → Running.** The CPU can be reached only from the Ready queue. These two are ready-made examples for the invalid-transition tests.

### Special cases

- **E1 – `init` is always Waiting:** `init` is created at tick 0 and stays in Waiting permanently. In real Linux, too, `init` spends almost all of its time in `wait()`, waiting for its children. It does not compete for the CPU, has no `burst_time`, and cannot be killed or deleted (`ProtectedProcessError`). *Why:* This way `init` can remain the root of the tree and the new parent of orphans without distorting the simulation's results.
- **E2 – Fork from a dead parent (`fork_failed`):** If a process's parent is already Terminated when its `creation_time` arrives, the process is never created. It is marked directly as Terminated: `termination_reason = fork_failed`, `termination_time = creation_time`. It appears in the log but is not included in the metrics. *Why:* A dead process cannot fork. This case is a good example for the instructor's "edge case" question.
- **Ready queue capacity:** When `READY_QUEUE_CAPACITY` (default `None`, i.e. unlimited) is full, New processes wait in New (T1 is postponed). This is a simple model of the long-term scheduler (admission control) in a real OS. The instructor may say "change the queue capacity" as a live change; it must be doable with a single line.

## 5. Simulation algorithm

The simulation runs with a single CPU, FCFS and non-preemptive. The clock advances tick by tick, and in each tick the steps are processed **always in the same order**. This order is the basis of determinism and will be implemented in the code exactly like this.

*Why FCFS?* Our topic is not scheduling but the process life cycle. FCFS is the simplest algorithm and the easiest to trace by hand. It also shows the "convoy effect", where a long process makes short ones wait, which is a good observation for the performance analysis.

### Order within a tick (t)

1. **I/O completion (T4):** Waiting processes with `io_remaining == 0` are appended to the end of the Ready queue (smaller PID first).
2. **Admission (T1):** New processes created in the previous tick or earlier are added to the Ready queue (in order of `creation_time`, then PID), as long as the capacity allows.
3. **Creation (fork):** Processes with `creation_time == t` become New. If the parent is Terminated, the process becomes `fork_failed` (E2).
4. **Dispatch (T2):** If the CPU is free, the process at the head of the queue becomes Running. If it is running for the first time, `first_run_time = t` is recorded.
5. **Execution:** The Running process's `remaining_time` decreases by 1 and its `cpu_used` increases by 1. The `waiting_time` of every process in Ready increases by 1. The `io_remaining` of every process in Waiting decreases by 1. If the CPU is free, this tick is recorded as "idle".
6. **End-of-tick checks (time is recorded as t+1):** If the Running process's `remaining_time` has reached 0, it becomes Terminated (T5). Otherwise, if `cpu_used == io_start`, it moves to Waiting (T3).

Then t is incremented by one. **The simulation** ends when all processes other than `init` are Terminated. The safety limit against an infinite loop is `MAX_TICKS = 1000`.

### Why this order?

- **Processes returning from I/O enter the queue before newcomers.** They have been in the system longer. Even if the rule looks arbitrary, because it is single and fixed the trace always comes out the same.
- **A newly created process does not become Ready in the same tick.** It is seen in New for at least one tick. This way the New state is actually visible in the table and in the trace.
- **Termination and I/O are checked at the end of the tick.** A process runs for exactly `burst_time` ticks, no less and no more.
- **An empty queue is not an error.** The CPU stays idle in that tick and it appears in the log. This is the answer to the instructor's "empty queue" question.

### User events (between ticks)

- **Kill (T6):** The selected process immediately becomes Terminated, `termination_time = t`, `termination_reason = killed`. If it was Running, the CPU is freed and a new dispatch happens in the next tick.
- **I/O request (T3):** Valid only for a Running process. `io_remaining = DEFAULT_IO_DURATION` (3) is set. It does not affect the I/O defined in the data.

### Termination policy: re-parenting

When a process becomes Terminated for whatever reason, the `ppid` of its **still-living children** (New, Ready, Running, Waiting) is set to 1. `original_ppid` keeps the old parent and an `ADOPT` event appears in the log. Children that have not been created yet (NotCreated) are not adopted; they become `fork_failed` when their creation time comes (E2).

**`ppid` and `original_ppid`:** During re-parenting, the simulation only sets `ppid` to 1; `original_ppid` does not change. `reset()` restores `ppid` from `original_ppid`. `save_processes` writes `original_ppid` as ppid, so that a file saved during the simulation also contains the original data. `remove_process`, on the other hand, sets both to 1, because it is a permanent change in the data.

*Why re-parenting?* In Linux and Unix, `init` adopts orphan processes. It has a real-life counterpart, the change is clearly visible in the tree view, and it gives a measurable observation in the results: "how many orphans were adopted". The alternative, cascading termination (killing the whole subtree), is less instructive.

### Event log (trace)

The simulation writes every change to a list: `tick, pid, name, from_state, to_state, event, note`. The `event` field is T1–T6, E1, E2, `CREATE`, `ADOPT`, `IDLE` or `LIMIT`. `LIMIT` is logged when `run_simulation` reaches `MAX_TICKS` and stops before the simulation has finished. In that case `analyze_results()` returns `finished: False`. This log is both shown in the UI and exported as CSV. This log is the evidence for the comparison with the manual trace. If the instructor says "add a field to the trace", a column is added here.

### Small example (verified by running the algorithm)

CPU usage tick by tick with the 5-row CSV from Section 2 (`–` = idle):

| Tick | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CPU | – | – | 2 | 2 | 2 | 3 | 3 | 4 | 4 | 5 | 5 | 4 | 4 | – | 5 | 5 | 5 |

- **Tick 7:** `login` (3) finishes, its child `bash` (4) is attached to `init`.
- **Tick 9:** `bash` goes to I/O (Waiting) after running for 2 ticks.
- **Tick 11:** `bash` returns from I/O. At the same time `gcc` (5) goes to I/O.
- **Tick 13:** `bash` finishes, `gcc` becomes an orphan and is attached to `init`. The CPU is idle because everyone is Waiting.
- **Tick 17:** `gcc` finishes, the simulation ends.

| PID | Name | Creation | First run | End | Turnaround | Waiting | Response |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | logger | 1 | 2 | 5 | 4 | 0 | 1 |
| 3 | login | 1 | 5 | 7 | 6 | 3 | 4 |
| 4 | bash | 3 | 7 | 13 | 10 | 3 | 4 |
| 5 | gcc | 6 | 9 | 17 | 11 | 2 | 3 |

CPU utilization: 14 of the 17 ticks are busy, i.e. 82%. This table will be used as the expected result of the "golden test" that checks the correctness of the code (Section 10).

## 6. Result analysis and metrics

`analyze_results()` returns only values that are actually calculated. In the instructor's grading, "performance analysis and interpretation" is worth 10 points. The brief also says "do not claim a metric you have not calculated".

### Per process (only `completed` ones)

| Metric | Formula | Meaning |
| --- | --- | --- |
| Turnaround | `termination_time − creation_time` | Time from creation to finish |
| Waiting | Number of ticks spent in Ready | Time spent waiting for the CPU |
| Response | `first_run_time − creation_time` | Time until the CPU is obtained for the first time |

`killed` and `fork_failed` processes are not included in the averages; they are counted separately. *Why:* The short turnaround of a process killed early would misleadingly lower the average.

### Overall

- Average turnaround, waiting and response time
- **CPU utilization** = busy ticks / total ticks
- **Throughput** = completed processes / total ticks
- Number of completed, killed and `fork_failed` processes
- **Number of adopted orphans** (ADOPT events)
- The maximum depth of the tree and the process with the most children

### Observations to interpret in the report

- **Convoy effect:** How does the waiting time of short processes increase when a process with a long `burst_time` (e.g. `backup`) is in front?
- **Effect of I/O:** When a process goes to I/O, the CPU passes to another one. How would CPU utilization change if there were no I/O? We can run the same data with the I/O fields empty and compare.
- **Orphans:** Which processes were adopted, and why?
- **Effect of kill:** When a parent is killed, its children that have not been created yet become `fork_failed`.

## 7. UI and visual outputs

There will be a simple, single-window Tkinter UI. The instructor does not give separate points for the UI, so the priority is being **correct and readable** rather than decoration. The UI does not enforce any rule itself; it only calls the `process_model` and `simulation` functions.

### Screen layout

- **Top bar (buttons):** Load CSV · Import CSV · Add · Update · Remove · Step · Run to end · Reset · Kill · I/O request · Save CSV · Export log. The current tick is shown next to them.
- **Left (main visual 1): Process tree + table.** A single `ttk.Treeview`. The tree structure shows the parent-child relationship, and the columns show PID, PPID, name, state, creation, burst, remaining, end. Rows are coloured by state. For an adopted process, the PPID is written like "1 (was 4)".
- **Top right (main visual 2): State timeline.** A `Canvas`. Each process is a row, each tick is a cell, and the cell colour shows the state at that tick. At the very top there is the CPU's Gantt row. This is the "timeline / Gantt chart" visual that the instructor gave as an example.
- **Bottom right: Event log.** A scrollable list of log lines.
- **Bottom: Results summary.** The overall metrics from Section 6.

### Why these visuals?

The tree directly shows "process creation" and the orphan topic. The timeline makes the life cycle and the comparison with the manual trace visible at a glance. A separate state diagram (like the one in Section 4) goes into the proposal as a static figure; there is no need to draw it in the application.

### Behaviour rules

- **Every error is shown in a message box** (`messagebox.showerror`); the application never crashes. The message contains the error's code (such as V4, T-geçersiz).
- **Add and Update use the same form.** In Add, the PID is automatically suggested as `max(pid) + 1` but can be changed.
- **After the simulation starts**, the Add, Update, Remove and Load buttons become disabled. They are re-enabled with Reset.
- **Kill and I/O request** act on the process selected in the table.

## 8. Code structure and function contract

There will be three separate modules, each with a single owner. The dependency is one-way: `main` → `simulation` → `process_model`. *Why:* Two people do not edit the same file, so there are no merge conflicts. Everyone can open and explain their own file in the oral exam.

### Folder structure

```
process-simulator/
├── process_model.py        # Canberk
├── simulation.py           # Beray
├── main.py                 # Zeynep
├── data/
│   ├── processes.csv       # 24 kayıtlık ana veri (Canberk)
│   ├── trace_example.csv   # 5 kayıtlık manual trace verisi
│   ├── unseen_practice.csv # demo provası için 5 yeni kayıt
│   └── invalid/            # her kural için hatalı örnek dosya
├── tests/
│   ├── test_process_model.py   # Canberk
│   ├── test_simulation.py      # Beray
│   └── test_integration.py     # Zeynep
├── docs/
│   ├── manual_trace.md
│   ├── contribution_log.md
│   └── screenshots/
└── README.md
```

### `process_model.py` (Canberk)

| Name | Signature | What it does |
| --- | --- | --- |
| `Process` | `@dataclass` | All the fields from Section 2 |
| `ProcessManager` | class | The single authoritative collection holding all processes: `processes: dict[int, Process]`, `locked: bool` |
| `load_processes` | `(path) -> None` | Reads the CSV, validates it, and puts it **in place of** the current data |
| `import_processes` | `(path) -> list[int]` | **Adds** the CSV to the current data, returns the added PIDs |
| `save_processes` | `(path) -> None` | Writes only the CSV fields |
| `add_process` | `(data: dict) -> Process` | Validates and adds (function 1) |
| `update_process` | `(pid, changes: dict) -> Process` | Validates and updates, the PID does not change (function 3) |
| `remove_process` | `(pid) -> list[int]` | Deletes, returns the children attached to `init` (function 2) |
| `get_process` | `(pid) -> Process` | `ProcessNotFoundError` if it does not exist |
| `get_children` | `(pid) -> list[int]` | List of children sorted by PID |
| `get_tree` | `() -> dict[int, list[int]]` | Parent → children for the tree view |
| `next_pid` | `() -> int` | `max(pid) + 1` |

### `simulation.py` (Beray)

| Name | Signature | What it does |
| --- | --- | --- |
| `TRANSITIONS` | `dict` | The table from Section 4, the single source of truth |
| `Event` | `@dataclass` | `tick, pid, name, from_state, to_state, event, note` |
| `Simulator` | `(manager: ProcessManager)` | `clock`, `ready_queue: deque`, `running_pid`, `events`, `timeline`, `cpu_timeline` |
| `reset` | `() -> None` | Returns to tick 0, resets the simulation fields, unlocks |
| `step` | `() -> list[Event]` | Advances one tick (Section 5) |
| `run_simulation` | `(max_ticks=MAX_TICKS) -> list[Event]` | Calls `step()` until finished (function 4) |
| `transition_process` | `(pid, new_state, event, note="") -> Event` | Checks the transition against the table and applies it |
| `terminate_process` | `(pid) -> Event` | User kill (T6) + re-parenting |
| `request_io` | `(pid, duration=DEFAULT_IO_DURATION) -> Event` | User I/O request (T3) |
| `is_finished` | `() -> bool` | Whether all processes other than `init` are Terminated |
| `analyze_results` | `() -> dict` | The metrics from Section 6 (function 5) |
| `export_log` | `(path) -> None` | Writes the event log to CSV |

**State constants:** `NEW = "New"`, `READY = "Ready"`, `RUNNING = "Running"`, `WAITING = "Waiting"`, `TERMINATED = "Terminated"`. `ALIVE_STATES = (NEW, READY, RUNNING, WAITING)` determines the "living" processes in re-parenting. At tick 0, `init` is set directly to Waiting without using `transition_process` (E1 event), because `transition_process` raises `ProtectedProcessError` for `init` and NotCreated → Waiting is not in the table.

**Data formats for the UI:**

- `timeline: dict[int, list[str]]`: for each PID, one state per tick (in PID order). If the process has not been created yet at that tick, `"-"` (`TIMELINE_NOT_CREATED`) is written. The value is the state after the tick's execution step (5) and before the end-of-tick checks (6).
- `cpu_timeline: list[int | None]`: the running PID per tick, `None` if the CPU is idle. `busy_ticks` is counted from this list.
- If `run_simulation` reaches `max_ticks` and the simulation has not finished, it logs a `LIMIT` event (`pid` empty, note `stopped at max_ticks=N`). If it is called again in the same tick, a second `LIMIT` is not written.

**`analyze_results()` keys:** `finished` (True if the simulation has completed), `per_process`, `avg_turnaround`, `avg_waiting`, `avg_response`, `total_ticks`, `busy_ticks`, `cpu_utilization`, `throughput`, `completed`, `killed`, `fork_failed`, `adopted`, `max_depth`, `most_children_pid`, `most_children_count`. Keys of the `per_process` records: `pid`, `name`, `creation_time`, `first_run_time`, `termination_time`, `reason`, `turnaround`, `waiting`, `response`.

### `main.py` (Zeynep)

There will be a single `App` class, which creates a `ProcessManager` and a `Simulator` and connects the buttons to them. On start-up, `data/processes.csv` will be loaded automatically. The run command is `python main.py`.

### Error classes

All of them derive from `ProcessError`; the UI catches all of them with a single `except ProcessError`.

| Class | File | When |
| --- | --- | --- |
| `ValidationError` | process_model | V1–V11 violation. All errors are in the `.errors` list |
| `ProcessNotFoundError` | process_model | Non-existent PID |
| `ProtectedProcessError` | process_model | Deleting or killing `init` |
| `SimulationRunningError` | process_model | Editing data during the simulation |
| `InvalidTransitionError` | simulation | A transition not in the table |

### Adjustable constants

Each one should be at the very top of its own file, in a single place. The instructor's live change questions usually target these.

| Constant | Value | File |
| --- | --- | --- |
| `MAX_BURST` | 20 | process_model |
| `MAX_IO` | 10 | process_model |
| `MAX_NAME_LEN` | 30 | process_model |
| `ROOT_PID` | 1 | process_model |
| `ROOT_NAME` | `"init"` | process_model |
| `NOT_CREATED` | `"NotCreated"` | process_model |
| `CSV_FIELDS` | Ordered tuple of the 7 CSV columns | process_model |
| `READY_QUEUE_CAPACITY` | `None` (unlimited) | simulation |
| `DEFAULT_IO_DURATION` | 3 | simulation |
| `MAX_TICKS` | 1000 | simulation |

### Coding rules

- Code, comments and UI texts will be in **English**, because the proposal is in English.
- Type hints will be used. Every function will have a one-line docstring.
- There will be no global variables; all state will be kept in `ProcessManager` and `Simulator`.
- Only the standard library will be used.

## 9. Data sets

`processes.csv` will contain **24 processes** describing the scenario in Section 1. The instructor wants at least 20; having 24 makes it look "meaningful" and guarantees that it does not drop below 20 when one or two records are deleted in the demo. Canberk will determine the exact numeric values and will run the algorithm to check that the result is meaningful.

### Contents of `processes.csv`

| Group | Processes | What it shows |
| --- | --- | --- |
| System | `init`, `logger`, `networkd`, `cron`, `sshd` | Direct children of `init`, the first level of the tree |
| Cron jobs | `logrotate`, `updatedb` | Short, periodic jobs |
| Student session | `login` → `bash` | Session chain |
| Compilation | `bash` → `gcc` → `cc1`, `as`, `ld` | 4-level deep tree, processes doing I/O |
| Program | `bash` → `a.out`, `python3` | User programs doing I/O |
| Browser | `bash` → `firefox` → 3 tabs | Many sibling processes. When `firefox` is killed, the 3 tabs become orphans |
| Backup | `bash` → `backup` (nohup) | Long `burst_time` (convoy effect). Becomes an orphan when `bash` finishes |
| Remote session | `sshd` → `sshd-session` → `bash` → `top`, `vim` | A second subtree |

**What the data set must provide:**

- At least 8 processes must have I/O (so that the Waiting state is seen often).
- There must be at least one long job (`burst_time` 15 or more).
- There must be at least one orphan **on its own**, i.e. a process whose parent finishes first without needing a kill.
- The CPU must be idle at least once.
- The `creation_time`s must be spread over 0–25 so that the tree grows over time.
- There must be no `fork_failed` on its own. This case will be shown only in the demo with a kill.

**Actual result (checked with the Section 5 algorithm):** The simulation lasts 64 ticks, CPU utilization is 94%. There are 11 ADOPT events and no `fork_failed` on its own. `backup` becomes an orphan on its own when `bash` finishes at tick 40. The CPU is idle at ticks 61–62 while `vim` waits for I/O.

### Other files

- **`trace_example.csv`:** The 5 rows from Section 2. The manual trace and the golden test use this file. The expected result is in the tables in Section 5.
- **`unseen_practice.csv`:** 5 new records to be imported into the main data and an edge case, for example a process whose `creation_time` is the last and whose parent has died by then. This file is for rehearsing part A of the instructor's demo. The edge case is `mailer` (PID 27): its parent `cron` finishes at tick 25, and because `mailer`'s creation time is tick 27, it becomes `fork_failed`.
- **`invalid/` folder:** An invalid file for each rule: `bad_header.csv` (V1), `missing_name.csv` (V2), `text_in_number.csv` (V3), `duplicate_pid.csv` (V4), `two_roots.csv` (V5), `missing_parent.csv` (V6), `child_before_parent.csv` (V7), `bad_burst.csv` (V8), `half_io.csv` (V9), `io_too_late.csv` (V10). Ready-made answers for part E (error handling) of the instructor's demo.

### Manual trace (`docs/manual_trace.md`)

With `trace_example.csv`, a table will be filled in tick by tick with pen and paper: at each tick, the Ready queue, the Running process and those in Waiting. It will then be compared line by line with the application's event log, and two screenshots will be added. In the demo, the instructor will choose 3–5 records. With the same method, a small CSV of `init` plus those records will be made, loaded and traced by hand. **Everyone must do this method themselves at least once.**

## 10. Test plan

The instructor wants at least 3 functional tests and 1 invalid-input test. We are writing 8 functional and 8 invalid-input tests, because testing is worth 15 points and error scenarios are asked about in the demo. The tests are written with `unittest` and run with the command `python -m unittest discover tests`. Its output will be saved to `docs/` as the test record.

### Functional tests

| Code | Test | Expected result | Owner |
| --- | --- | --- | --- |
| F1 | Loading `processes.csv` | 24 processes, all NotCreated, tree correct | Canberk |
| F2 | Adding a valid process | Present in the collection, fields correct | Canberk |
| F3 | Updating `burst_time` | Value changed, PID stayed the same | Canberk |
| F4 | Deleting a process with children | The children's `ppid` became 1 | Canberk |
| F5 | FCFS order and smaller PID on ties | Of 2 processes arriving in the same tick, the smaller PID runs first | Beray |
| F6 | I/O path | New → Ready → Running → Waiting → Ready → Running → Terminated, at the correct ticks | Beray |
| F7 | Parent kill | Parent Terminated (`killed`), living children attached to `init`, not-yet-created child `fork_failed` | Beray |
| F8 | **Golden test:** `trace_example.csv` | Event log and metrics exactly the same as the tables in Section 5 | Beray |

### Invalid-input and edge case tests

| Code | Test | Expected result | Owner |
| --- | --- | --- | --- |
| I1 | Same PID twice | `ValidationError` [V4], no record is added | Canberk |
| I2 | Non-existent PPID | `ValidationError` [V6] | Canberk |
| I3 | `burst_time` = 0, -3, `abc` | `ValidationError` [V8] / [V3] | Canberk |
| I4 | `io_start ≥ burst_time` | `ValidationError` [V10] | Canberk |
| I5 | Forcing a New → Running transition | `InvalidTransitionError` | Beray |
| I6 | Killing or deleting `init` | `ProtectedProcessError` | Beray |
| I7 | Empty Ready queue | No crash, an `IDLE` event is logged | Beray |
| I8 | Adding during the simulation | `SimulationRunningError` | Zeynep |

Zeynep also tests the following in `test_integration.py`: load CSV → add process → run the simulation → metrics calculated → log exported. This test is written without the UI, only with the modules.

*Why is the golden test so important?* Algorithm correctness is worth 20 points and the instructor wants a "manual cross-check". F8 automatically proves that the manual trace and the code produce exactly the same output. If someone breaks something in the code, this test is the first to break.

## 11. Task distribution and this week's plan

The roles stay as in the brief. The project finishes in 4 days this week, and the instructor's 4 checkpoints are spread over these 4 days. *Why:* The instructor wants dated evidence of progress but does not require it to be spread over weeks.

| Day | Canberk (data) | Beray (simulation) | Zeynep (UI, tests) | Checkpoint |
| --- | --- | --- | --- | --- |
| 1 | Open the GitHub repository. Write `process_model.py`. Prepare drafts of `trace_example.csv` and `processes.csv` | Read this document, write the `simulation.py` skeleton and `TRANSITIONS` | Make the UI sketch, set up the `main.py` skeleton with fake data | **CP1:** Scenario, model, 20+ records, task distribution |
| 2 | Write the `invalid/` files and the F1–F4 and I1–I4 tests | `step()`, `run_simulation()`, kill, I/O. Do the manual trace by hand. F8 golden test | Connect the real modules, show the tree and the table. Draw the flowchart | **CP2:** UI sketch, flowchart, validation, first prototype |
| 3 | Check the data set with the simulation and fix it. Proposal Sections 3–4 | `analyze_results()`, `export_log()`, F5–F7 and I5–I7. Proposal Section 5 | Timeline, log and summary panels. README. Proposal Sections 1–2 and 6–7 | **CP3:** Working simulation, tests, known issues, revision history |
| 4 | All together: end-to-end trial, screenshots, rehearsal with `unseen_practice.csv`, error scenarios, performance interpretation, contribution table. Everyone explains their own code to the others and tries one live change |  |  | **Final submission** |

### Rules

- **Push at the end of every day.** Commit messages must be meaningful, for example `Add V7 parent-time validation`. The GitHub history becomes evidence of both the checkpoints and the revision history.
- **Everyone edits only their own files.** Anyone who sees a bug in someone else's file does not fix it themselves, but writes to its owner.
- **If a contract in this document is to change** (field name, function signature, rule), the group is written to first, then the document is updated.
- **Canberk's `process_model.py` must be ready by the end of day 1,** because the other two depend on it. Until then, Beray and Zeynep can work with small fake classes based on the signatures.

## 12. Evidence, proposal and demo preparation

### Contribution log (`docs/contribution_log.md`)

At the end of every day, everyone writes what they did in one row. The GitHub commits are the evidence for this.

### Proposal sections and owners

| # | Section | Its source in this document | Written by |
| --- | --- | --- | --- |
| 1 | Cover | – | Zeynep |
| 2 | Introduction (topic, SDG, scenario, problem, objectives, scope) | Section 1 | Zeynep |
| 3 | Simulation model (entities, fields, input/output, functions, algorithm) | Sections 2, 4, 5, 8 | Canberk + Beray |
| 4 | Sample data and validation rules | Sections 3, 9 | Canberk |
| 5 | System design (flowchart, UI sketch, algorithm) | Sections 5, 7 | Beray + Zeynep |
| 6 | Test plan and manual trace | Sections 10, 9 | Zeynep + Beray |
| 7 | Task distribution and timeline | Section 11 | Zeynep |
| 8 | References | – | Everyone |

**Suggested references:** Silberschatz, Galvin and Gagne, *Operating System Concepts* (process chapter). Tanenbaum and Bos, *Modern Operating Systems*. The official Python documentation (`tkinter`, `csv`, `unittest`). The Linux `fork(2)` and `wait(2)` man pages (for orphan and `init` behaviour). Check the edition and chapter details before they go into the proposal.

### Demo preparation checklist

- [ ] Import or manually enter the instructor's 5 new records, run them and explain the result (rehearse with `unseen_practice.csv`)
- [ ] Trace 3–5 records by hand and compare with the application (each person at least once)
- [ ] Each person should be able to explain one OS principle, one design decision and one test result (the "Why" parts in this document are exactly for this)
- [ ] Live change rehearsal: change `MAX_BURST`, set `READY_QUEUE_CAPACITY = 3`, add a column to the event log
- [ ] Error scenario rehearsal: load each file in the `invalid/` folder, try to kill `init`, run with an empty queue

### Questions for the instructor

- [ ] Is there an SDG assigned to us? (It will go into the Introduction section. If not, SDG 4 Quality Education makes sense, because the project is educational.)
- [ ] The exact submission date and how the checkpoints will be submitted
- [ ] The course code and the instructor's name (for the cover)
- [ ] Can the proposal and the application be submitted at the same time?
