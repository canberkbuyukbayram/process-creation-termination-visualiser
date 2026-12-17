# Process Creation and Termination Visualiser

An educational simulator, built as a course project, that shows how an operating system creates and
terminates processes. It loads a process tree from a CSV file and runs it tick by tick on a single
CPU with non-preemptive FCFS scheduling, showing the five-state lifecycle (New, Ready, Running,
Waiting, Terminated) and the re-parenting of orphan processes to `init`. Everything is displayed in
a Tkinter GUI. It is a teaching model, not a real process manager: no real processes are created.

![Run to end with data/processes.csv](docs/screenshots/01_run_to_end_processes_csv.png)

## Features

- **CSV data:** load a process tree (replace the current data), import records into it, and save it back to CSV.
- **Editing:** add, update and remove processes (only before the simulation starts or after Reset).
  Removing a process attaches its children to `init`.
- **Simulation:** advance one tick with **Step** or run until every process has finished with **Run to end**;
  **Reset** returns to tick 0.
- **User events:** kill the selected process or send it to I/O between ticks.
- **Validation rules V1–V11:** every file and every manual edit is checked; an invalid file is rejected as
  a whole and all errors are listed with their line number and rule code (e.g. `Line 5 [V4]: duplicate PID 3`).
- **State transitions T1–T6:** admission, dispatch, I/O request, I/O completion, exit and kill. Any other
  transition is rejected. Special cases: `init` stays Waiting (E1), and a process whose parent has already
  terminated is never created (`fork_failed`, E2).
- **Re-parenting:** when a process terminates, its living children are adopted by `init` (`ADOPT` event).
- **Views:** process tree with a table, a state timeline with a CPU Gantt row, and an event log that can be
  exported as CSV.
- **Metrics:** average turnaround, waiting and response time, CPU utilisation, throughput, numbers of
  completed, killed and `fork_failed` processes, adopted orphans, maximum tree depth and the process with
  the most children.

For example, running `data/processes.csv` (24 processes) to the end takes 64 ticks with 93.8% CPU
utilisation and 11 adopted orphans.

## Requirements

- **Python 3.12** with **tkinter**. Only the standard library is used (`tkinter`, `csv`, `dataclasses`,
  `collections`, `unittest`); there are no third-party packages.
- On macOS with Homebrew Python, tkinter is a separate package: `brew install python-tk@3.12`.
- Check that tkinter works with `python3.12 -m tkinter` (a small window should open).

On macOS the plain `python3` command may start an older system Python, so use `python3.12`.
On Windows, use `py -3.12` in place of `python3.12`.

## How to run

From the project folder:

```bash
python3.12 main.py
```

`data/processes.csv` is loaded automatically on start-up. Other data sets are in `data/`:
`trace_example.csv` (5 processes, used for the manual trace and the golden test),
`unseen_practice.csv` (5 extra records to import) and `invalid/` (one invalid file per validation rule).

## How to test

```bash
python3.12 -m unittest discover tests
```

There are 54 tests. The golden test (F8) runs `data/trace_example.csv` and checks the CPU timeline and
the per-process metrics against values worked out by hand; the same trace is written out tick by tick
in [docs/manual_trace.md](docs/manual_trace.md).

## Project structure

```
process-simulator/
├── main.py             # Tkinter GUI
├── simulation.py       # simulation engine: tick order, transitions, metrics, event log export
├── process_model.py    # data model, CSV load/import/save, validation V1–V11
├── data/               # processes.csv, trace_example.csv, unseen_practice.csv, invalid/
├── tests/              # test_process_model.py, test_simulation.py, test_integration.py
└── docs/               # design decisions, manual trace, UI sketch, flowcharts, logs, screenshots
```

The design decisions, data model, validation rules and function contract are described in
[docs/decisions.md](docs/decisions.md).

## Screenshots

| | |
| --- | --- |
| ![Start-up screen](docs/screenshots/04_startup.png) | ![Validation error for a duplicate PID](docs/screenshots/05_error_duplicate_pid.png) |
| Start-up with `data/processes.csv` loaded | Validation error for a duplicate PID |
| ![Killing firefox at tick 11](docs/screenshots/06_kill_firefox_at_tick_11.png) | ![Importing unseen_practice.csv and running it](docs/screenshots/07_unseen_practice_import_run.png) |
| Killing `firefox` at tick 11 | Importing `unseen_practice.csv` and running to the end |

## Team

| Member | Responsible for |
| --- | --- |
| Canberk Büyükbayram | `process_model.py` (data model, CSV handling, validation, data sets) |
| Beray Topal | `simulation.py` (simulation engine, metrics, event log) |
| Zeynep Yıldırım | `main.py` (GUI) |

## Course

SENG321 Introduction to Operating Systems, Hasan Kalyoncu University, Fall 2026.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
