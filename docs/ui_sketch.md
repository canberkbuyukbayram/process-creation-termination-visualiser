# UI Sketch (Checkpoint 2)

Owner: Zeynep · Source: `docs/decisions.md` Section 7

A single Tkinter window. The UI never applies a rule itself: every button calls a
`ProcessManager` (`process_model.py`) or `Simulator` (`simulation.py`) method, and
every `ProcessError` is shown in a message box.

## Main window

```
+--------------------------------------------------------------------------------------------------+
| Process Creation and Termination Simulator                                                _ [] X |
+--------------------------------------------------------------------------------------------------+
| [Load CSV] [Import CSV] [Add] [Update] [Remove] [Step] [Run to end] [Reset] [Kill] [I/O request] |
| [Save CSV] [Export log]                                                     Tick: 17 (finished)  |
+-----------------------------------------------+--------------------------------------------------+
| PROCESS TREE + TABLE (ttk.Treeview)           | STATE TIMELINE (Canvas)                          |
|                                               | tick       0    5    10   15                     |
| Name         PID PPID      State  Cr Bu Re End| CPU      . . 2 2 2 3 3 4 4 5 5 4 4 . 5 5 5       |
| v init         1 0         Waiting 0  -  -  - | 1 init   W W W W W W W W W W W W W W W W W       |
|   > logger     2 1         Term.   1  3  0  5 | 2 logger - N # # # T T T T T T T T T T T T       |
|   > login      3 1         Term.   1  2  0  7 | 3 login  - N R R R # # T T T T T T T T T T       |
|   > bash       4 1 (was 3) Term.   3  4  0 13 | 4 bash   - - - N R R R # # W W # # T T T T       |
|   > gcc        5 1 (was 4) Term.   6  5  0 17 | 5 gcc    - - - - - - N R R # # W W W # # #       |
|                                               |                                                  |
| rows are coloured by state                    | legend: N New  R Ready  # Running                |
|                                               |         W Waiting  T Terminated  - not created   |
|                                               +--------------------------------------------------+
|                                               | EVENT LOG (scrollable)                           |
|                                               | tick pid name   from     to         event        |
|                                               | 7    3   login  Running  Terminated T5           |
|                                               | 7    4   bash   Ready    Ready      ADOPT        |
|                                               | ...                                              |
+-----------------------------------------------+--------------------------------------------------+
| RESULTS: avg turnaround 7.75 | avg waiting 2.00 | avg response 3.00 | CPU 82.4% | thr. 0.235     |
|          ticks 17 | completed 4 | killed 0 | fork_failed 0 | adopted 2 | max depth 3             |
+--------------------------------------------------------------------------------------------------+
```

## Add / Update dialog

`Add` and `Update` use the same form. On `Add` the PID field is pre-filled with
`next_pid()` and can be changed; on `Update` it is read-only (a PID cannot change).

```
+------------------------------+
| Add process               X  |
+------------------------------+
| pid           [ 25        ]  |
| ppid          [           ]  |
| name          [           ]  |
| creation_time [           ]  |
| burst_time    [           ]  |
| io_start      [           ]  |
| io_duration   [           ]  |
|                              |
|        [ Save ]  [ Cancel ]  |
+------------------------------+
```

## Behaviour rules

| Situation | What the UI does |
| --- | --- |
| Program starts | `data/processes.csv` is loaded automatically |
| Any `ProcessError` (V1–V11, not found, protected, running, invalid transition) | `messagebox.showerror` with the full message and rule codes; the app keeps running |
| `manager.locked` is `True` (simulation started) | Load, Add, Update and Remove are disabled until Reset |
| Kill / I/O request | Work on the row selected in the tree |
| Re-parented process | PPID column shows `1 (was 4)` |
| Process not created yet | State column shows `–` |
