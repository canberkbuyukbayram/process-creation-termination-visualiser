"""Tkinter user interface for the process simulator (owner: Zeynep)."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from process_model import CSV_FIELDS, NOT_CREATED, PathLike, ProcessError, ProcessManager
from simulation import NEW, READY, RUNNING, TERMINATED, WAITING, Simulator

# --- UI constants -------------------------------------------------------------
DEFAULT_DATA = Path(__file__).resolve().parent / "data" / "processes.csv"
CELL_W = 18
ROW_H = 18
LABEL_W = 130
HEADER_H = 22
STATE_COLORS = {
    NEW: "#fde68a",
    READY: "#93c5fd",
    RUNNING: "#86efac",
    WAITING: "#fca5a5",
    TERMINATED: "#d1d5db",
}
CPU_COLOR = "#4ade80"
EMPTY_COLOR = "#ffffff"
LOG_COLUMNS = ("tick", "pid", "name", "from_state", "to_state", "event", "note")
TREE_COLUMNS = ("pid", "ppid", "state", "creation", "burst", "remaining", "end")
LOCKED_BUTTONS = ("Load CSV", "Import CSV", "Add", "Update", "Remove")


class ProcessForm(tk.Toplevel):
    """Shared Add/Update dialog; returns the entered fields as strings."""

    def __init__(self, parent: tk.Tk, title: str, values: dict[str, str], pid_editable: bool) -> None:
        """Build one labelled entry per CSV field."""
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.result: dict[str, str] | None = None
        self.entries: dict[str, ttk.Entry] = {}
        for row, field in enumerate(CSV_FIELDS):
            ttk.Label(self, text=field).grid(row=row, column=0, sticky="w", padx=8, pady=3)
            entry = ttk.Entry(self, width=24)
            entry.insert(0, values.get(field, ""))
            if field == "pid" and not pid_editable:
                entry.state(["readonly"])
            entry.grid(row=row, column=1, padx=8, pady=3)
            self.entries[field] = entry
        buttons = ttk.Frame(self)
        buttons.grid(row=len(CSV_FIELDS), column=0, columnspan=2, pady=8)
        ttk.Button(buttons, text="Save", command=self._save).pack(side="left", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="left", padx=4)
        self.bind("<Return>", lambda _e: self._save())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()
        self.entries["ppid" if not pid_editable else "pid"].focus_set()

    def _save(self) -> None:
        """Store the entered values and close the dialog."""
        self.result = {field: entry.get().strip() for field, entry in self.entries.items()}
        self.destroy()


class App(tk.Tk):
    """Main window: buttons, process tree, state timeline, event log and results."""

    def __init__(self, data_path: PathLike = DEFAULT_DATA) -> None:
        """Create the model objects, build the window and load the default data."""
        super().__init__()
        self.title("Process Creation and Termination Simulator")
        self.geometry("1280x720")
        self.minsize(1000, 600)
        if self.tk.call("tk", "windowingsystem") == "win32":
            self.state("zoomed")  # fill the screen so the results panel is always visible
        self.manager = ProcessManager()
        self.sim = Simulator(self.manager)
        self.buttons: dict[str, ttk.Button] = {}
        self.tick_var = tk.StringVar()
        self.summary_var = tk.StringVar()
        self._build_toolbar()
        self._build_summary()  # packed before the body so it always keeps its space
        self._build_body()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.report_callback_exception = self._on_unexpected_error  # type: ignore[assignment]
        if self._run(lambda: self.manager.load_processes(data_path)):
            self.sim.reset()
        self.refresh()

    # -- layout --
    def _build_toolbar(self) -> None:
        """Create the button bar and the tick label (decisions.md Section 7)."""
        bar = ttk.Frame(self, padding=4)
        bar.pack(side="top", fill="x")
        actions: list[tuple[str, Callable[[], None]]] = [
            ("Load CSV", self.on_load), ("Import CSV", self.on_import), ("Add", self.on_add),
            ("Update", self.on_update), ("Remove", self.on_remove), ("Step", self.on_step),
            ("Run to end", self.on_run), ("Reset", self.on_reset), ("Kill", self.on_kill),
            ("I/O request", self.on_io), ("Save CSV", self.on_save), ("Export log", self.on_export),
        ]
        for text, command in actions:
            button = ttk.Button(bar, text=text, command=command)
            button.pack(side="left", padx=2)
            self.buttons[text] = button
        ttk.Label(bar, textvariable=self.tick_var, font=("TkDefaultFont", 11, "bold")).pack(side="right", padx=8)

    def _build_body(self) -> None:
        """Create the tree (left), timeline (right top) and event log (right bottom)."""
        body = ttk.PanedWindow(self, orient="horizontal")
        body.pack(side="top", fill="both", expand=True, padx=4)

        left = ttk.Frame(body)
        self.tree = ttk.Treeview(left, columns=TREE_COLUMNS, selectmode="browse")
        self.tree.heading("#0", text="Name")
        self.tree.column("#0", width=170)
        headings = {"pid": "PID", "ppid": "PPID", "state": "State", "creation": "Created",
                    "burst": "Burst", "remaining": "Remaining", "end": "End"}
        widths = {"ppid": 85, "state": 80, "remaining": 80}
        for column in TREE_COLUMNS:
            self.tree.heading(column, text=headings[column])
            self.tree.column(column, width=widths.get(column, 60), anchor="center")
        for state, color in STATE_COLORS.items():
            self.tree.tag_configure(state, background=color)
        tree_scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")
        body.add(left, weight=1)

        right = ttk.PanedWindow(body, orient="vertical")
        timeline_frame = ttk.LabelFrame(right, text="State timeline (top row: CPU)")
        self.canvas = tk.Canvas(timeline_frame, background="white", height=360)
        x_scroll = ttk.Scrollbar(timeline_frame, orient="horizontal", command=self.canvas.xview)
        y_scroll = ttk.Scrollbar(timeline_frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=x_scroll.set, yscrollcommand=y_scroll.set)
        x_scroll.pack(side="bottom", fill="x")
        y_scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        right.add(timeline_frame, weight=3)

        log_frame = ttk.LabelFrame(right, text="Event log")
        self.log = ttk.Treeview(log_frame, columns=LOG_COLUMNS, show="headings", height=8)
        for column in LOG_COLUMNS:
            self.log.heading(column, text=column)
            self.log.column(column, width=220 if column == "note" else 70, anchor="w")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=log_scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")
        right.add(log_frame, weight=2)
        body.add(right, weight=2)

    def _build_summary(self) -> None:
        """Create the results line at the bottom."""
        frame = ttk.LabelFrame(self, text="Results", padding=4)
        frame.pack(side="bottom", fill="x", padx=4, pady=4)
        ttk.Label(frame, textvariable=self.summary_var, font=("TkFixedFont", 10)).pack(anchor="w")

    # -- error handling --
    def _run(self, action: Callable[[], Any]) -> bool:
        """Run an action; show any ProcessError in a message box instead of crashing."""
        try:
            action()
        except ProcessError as exc:
            errors = getattr(exc, "errors", None) or [str(exc)]
            messagebox.showerror(type(exc).__name__, "\n".join(errors[:40])
                                 + (f"\n... and {len(errors) - 40} more" if len(errors) > 40 else ""), parent=self)
            return False
        return True

    def _on_unexpected_error(self, exc_type: type, exc: BaseException, _tb: Any) -> None:
        """Show any other error in a message box so the window keeps running."""
        messagebox.showerror("Unexpected error", f"{exc_type.__name__}: {exc}", parent=self)

    def _act(self, action: Callable[[], Any]) -> None:
        """Run an action safely, then redraw everything."""
        self._run(action)
        self.refresh()

    def _selected_pid(self) -> int | None:
        """Return the PID of the selected tree row, or warn and return None."""
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("No selection", "Select a process in the tree first.", parent=self)
            return None
        return int(selection[0])

    # -- button handlers --
    def on_load(self) -> None:
        """Replace all data with a CSV file."""
        path = filedialog.askopenfilename(parent=self, filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if path:
            self._act(lambda: (self.manager.load_processes(path), self.sim.reset()))

    def on_import(self) -> None:
        """Add the records of a CSV file to the current data."""
        path = filedialog.askopenfilename(parent=self, filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if path:
            self._act(lambda: (self.manager.import_processes(path), self.sim.reset()))

    def on_add(self) -> None:
        """Open the form and add a new process."""
        form = ProcessForm(self, "Add process", {"pid": str(self.manager.next_pid())}, pid_editable=True)
        self.wait_window(form)
        if form.result is not None:
            data = form.result
            self._act(lambda: (self.manager.add_process(data), self.sim.reset()))

    def on_update(self) -> None:
        """Open the form for the selected process and apply the changes."""
        pid = self._selected_pid()
        if pid is None:
            return
        p = self.manager.processes[pid]
        values = {"pid": p.pid, "ppid": p.original_ppid, "name": p.name, "creation_time": p.creation_time,
                  "burst_time": p.burst_time, "io_start": p.io_start, "io_duration": p.io_duration}
        form = ProcessForm(self, f"Update process {pid}",
                           {k: "" if v is None else str(v) for k, v in values.items()}, pid_editable=False)
        self.wait_window(form)
        if form.result is not None:
            changes = {k: v for k, v in form.result.items() if k != "pid"}
            self._act(lambda: (self.manager.update_process(pid, changes), self.sim.reset()))

    def on_remove(self) -> None:
        """Remove the selected process after a confirmation."""
        pid = self._selected_pid()
        if pid is not None and messagebox.askyesno(
                "Remove process", f"Remove PID {pid}? Its children will be re-parented to init.", parent=self):
            self._act(lambda: (self.manager.remove_process(pid), self.sim.reset()))

    def on_step(self) -> None:
        """Advance the simulation by one tick."""
        if self.sim.is_finished():
            messagebox.showinfo("Finished", "The simulation has finished. Press Reset to start again.", parent=self)
            return
        self._act(self.sim.step)

    def on_run(self) -> None:
        """Run the simulation until it finishes."""
        self._act(self.sim.run_simulation)

    def on_reset(self) -> None:
        """Go back to tick 0 and unlock editing."""
        self._act(self.sim.reset)

    def on_kill(self) -> None:
        """Kill the selected process (T6)."""
        pid = self._selected_pid()
        if pid is not None:
            self._act(lambda: self.sim.terminate_process(pid))

    def on_io(self) -> None:
        """Send the selected Running process to I/O (T3)."""
        pid = self._selected_pid()
        if pid is not None:
            self._act(lambda: self.sim.request_io(pid))

    def on_save(self) -> None:
        """Save the process data (CSV fields only)."""
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", filetypes=[("CSV files", "*.csv")])
        if path:
            self._act(lambda: self.manager.save_processes(path))

    def on_export(self) -> None:
        """Export the event log as CSV."""
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv",
                                            initialfile="event_log.csv", filetypes=[("CSV files", "*.csv")])
        if path:
            self._act(lambda: self.sim.export_log(path))

    # -- drawing --
    def refresh(self) -> None:
        """Redraw every panel from the manager and simulator state."""
        locked = self.manager.locked
        for name in LOCKED_BUTTONS:
            self.buttons[name].state(["disabled"] if locked else ["!disabled"])
        state = "finished" if self.sim.clock and self.sim.is_finished() else ("running" if locked else "editing")
        self.tick_var.set(f"Tick: {self.sim.clock}   ({state})")
        self._draw_tree()
        self._draw_timeline()
        self._draw_log()
        self._draw_summary()

    def _draw_tree(self) -> None:
        """Fill the Treeview with the parent-child tree, keeping the selection."""
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        tree = self.manager.get_tree()
        procs = self.manager.processes

        def insert(pid: int, parent: str) -> None:
            """Insert one process and its children."""
            p = procs[pid]
            ppid = str(p.ppid) if p.ppid == p.original_ppid else f"{p.ppid} (was {p.original_ppid})"
            state = "–" if p.state == NOT_CREATED else p.state
            values = (p.pid, ppid, state, p.creation_time, "" if p.burst_time is None else p.burst_time,
                      "" if p.burst_time is None else p.remaining_time,
                      "" if p.termination_time is None else p.termination_time)
            self.tree.insert(parent, "end", iid=str(pid), text=p.name, values=values, open=True, tags=(p.state,))
            for child in tree.get(pid, []):
                insert(child, str(pid))

        for pid in sorted(p.pid for p in procs.values() if p.ppid not in procs):
            insert(pid, "")
        keep = [iid for iid in selected if self.tree.exists(iid)]
        if keep:
            self.tree.selection_set(keep)
            self.tree.see(keep[0])

    def _draw_timeline(self) -> None:
        """Draw one row per process and a CPU row on top; one cell per tick."""
        c = self.canvas
        c.delete("all")
        cpu = list(getattr(self.sim, "cpu_timeline", []))
        timeline: dict[int, list[str]] = getattr(self.sim, "timeline", {})
        ticks = max([len(cpu)] + [len(v) for v in timeline.values()])
        pids = sorted(timeline)
        legend_x = LABEL_W
        for state, color in [*STATE_COLORS.items(), ("CPU busy", CPU_COLOR)]:
            c.create_rectangle(legend_x, 4, legend_x + 12, 16, fill=color, outline="#555")
            c.create_text(legend_x + 16, 10, text=state, anchor="w", font=("TkDefaultFont", 8))
            legend_x += 90
        top = HEADER_H + 14
        for t in range(ticks):
            if t % 5 == 0:
                c.create_text(LABEL_W + t * CELL_W + CELL_W / 2, top - 7, text=str(t), font=("TkDefaultFont", 7))
        rows: list[tuple[str, list[tuple[str, str]]]] = [
            ("CPU", [(CPU_COLOR if pid is not None else EMPTY_COLOR, "" if pid is None else str(pid)) for pid in cpu])]
        for pid in pids:
            name = self.manager.processes[pid].name if pid in self.manager.processes else "?"
            rows.append((f"{pid} {name}", [(STATE_COLORS.get(s, EMPTY_COLOR), "") for s in timeline[pid]]))
        for r, (label, cells) in enumerate(rows):
            y = top + r * ROW_H
            c.create_text(4, y + ROW_H / 2, text=label[:18], anchor="w",
                          font=("TkDefaultFont", 8, "bold" if r == 0 else "normal"))
            for t, (color, text) in enumerate(cells):
                x = LABEL_W + t * CELL_W
                c.create_rectangle(x, y, x + CELL_W, y + ROW_H, fill=color, outline="#e5e7eb")
                if text:
                    c.create_text(x + CELL_W / 2, y + ROW_H / 2, text=text, font=("TkDefaultFont", 7))
        c.configure(scrollregion=(0, 0, LABEL_W + max(ticks, 1) * CELL_W + 20, top + len(rows) * ROW_H + 10))

    def _draw_log(self) -> None:
        """Show the event log, newest at the bottom."""
        self.log.delete(*self.log.get_children())
        for e in self.sim.events:
            pid = "" if e.pid is None else e.pid
            self.log.insert("", "end", values=(e.tick, pid, e.name, e.from_state, e.to_state, e.event, e.note))
        children = self.log.get_children()
        if children:
            self.log.see(children[-1])

    def _draw_summary(self) -> None:
        """Show the Section 6 metrics once the simulation has started."""
        if self.sim.clock == 0:
            self.summary_var.set(f"{len(self.manager.processes)} processes loaded. Press Step or Run to end.")
            return
        r = self.sim.analyze_results()
        status = "finished" if r["finished"] else "not finished yet (averages cover completed processes only)"
        busiest = "-" if r["most_children_pid"] is None else f"PID {r['most_children_pid']} ({r['most_children_count']})"
        self.summary_var.set(
            f"[{status}]\n"
            f"avg turnaround {r['avg_turnaround']:.2f} | avg waiting {r['avg_waiting']:.2f} | "
            f"avg response {r['avg_response']:.2f} | CPU utilization {r['cpu_utilization']:.1%} | "
            f"throughput {r['throughput']:.3f}/tick\n"
            f"ticks {r['total_ticks']} | completed {r['completed']} | killed {r['killed']} | "
            f"fork_failed {r['fork_failed']} | adopted orphans {r['adopted']} | max tree depth {r['max_depth']} | "
            f"most children {busiest}"
        )


def main() -> None:
    """Start the application."""
    App().mainloop()


if __name__ == "__main__":
    main()
