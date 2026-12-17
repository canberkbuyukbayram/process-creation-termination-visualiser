"""Process data model, CSV loading/saving and validation rules V1-V11 (owner: Canberk)."""

from __future__ import annotations

import csv
import os
import re
from dataclasses import dataclass

# --- Tunable constants (see docs/decisions.md section 8) ---------------------
MAX_BURST = 20
MAX_IO = 10
MAX_NAME_LEN = 30
ROOT_PID = 1

ROOT_NAME = "init"
NOT_CREATED = "NotCreated"
CSV_FIELDS = ("pid", "ppid", "name", "creation_time", "burst_time", "io_start", "io_duration")
INT_FIELDS = ("pid", "ppid", "creation_time", "burst_time", "io_start", "io_duration")
REQUIRED_FIELDS = ("pid", "ppid", "name", "creation_time")

_INT_PATTERN = re.compile(r"[+-]?[0-9]+")

PathLike = str | os.PathLike


# --- Errors ------------------------------------------------------------------
class ProcessError(Exception):
    """Base class for every error the model and simulation raise."""


class ValidationError(ProcessError):
    """One or more V1-V11 rule violations; all messages are in .errors."""

    def __init__(self, errors: list[str]) -> None:
        """Store every error message and join them for str()."""
        self.errors: list[str] = list(errors)
        super().__init__("\n".join(self.errors))


class ProcessNotFoundError(ProcessError):
    """No process with the requested PID exists."""


class ProtectedProcessError(ProcessError):
    """The operation is not allowed on init (PID 1)."""


class SimulationRunningError(ProcessError):
    """Data cannot be edited while the simulation is running."""


# --- Data model --------------------------------------------------------------
@dataclass
class Process:
    """One process: CSV fields first, then fields filled by the simulation."""

    # Fields read from the CSV
    pid: int
    ppid: int
    name: str
    creation_time: int
    burst_time: int | None = None
    io_start: int | None = None
    io_duration: int | None = None
    # Fields filled by the simulation
    state: str = NOT_CREATED
    remaining_time: int | None = None  # set to burst_time in __post_init__
    cpu_used: int = 0
    io_remaining: int = 0
    io_done: bool = False
    first_run_time: int | None = None
    waiting_time: int = 0
    termination_time: int | None = None
    termination_reason: str | None = None
    original_ppid: int | None = None  # set to ppid in __post_init__

    def __post_init__(self) -> None:
        """Fill remaining_time and original_ppid from the CSV fields."""
        if self.remaining_time is None:
            self.remaining_time = self.burst_time or 0
        if self.original_ppid is None:
            self.original_ppid = self.ppid


# --- Validation helpers ------------------------------------------------------
Row = tuple[str, dict[str, str]]  # (label such as "Line 7", raw text values)


def _fmt(label: str, code: str, message: str) -> str:
    """Format one error as 'Line 7 [V4]: duplicate PID 12'."""
    return f"{label} [{code}]: {message}"


def _check_single_row(label: str, raw: dict[str, str]) -> tuple[dict[str, int | str | None], list[str]]:
    """Apply the rules that need only one row (V2, V3, V4 range, V5 shape, V8-V11)."""
    errors: list[str] = []
    values: dict[str, int | str | None] = {}

    for name in CSV_FIELDS:
        text = raw.get(name, "")
        if name == "name" or text == "":
            values[name] = text or None
        elif _INT_PATTERN.fullmatch(text):
            values[name] = int(text)
        else:
            values[name] = None
            errors.append(_fmt(label, "V3", f"{name} must be a whole number, got '{text}'"))

    pid, ppid = values["pid"], values["ppid"]
    is_root = pid == ROOT_PID or ppid == 0

    # V2: required fields
    for name in REQUIRED_FIELDS:
        if raw.get(name, "") == "":
            errors.append(_fmt(label, "V2", f"{name} is required"))
    if not is_root and raw.get("burst_time", "") == "":
        errors.append(_fmt(label, "V2", "burst_time is required (only init may leave it empty)"))

    # V11: name
    proc_name = values["name"]
    if isinstance(proc_name, str):
        if len(proc_name) > MAX_NAME_LEN:
            errors.append(_fmt(label, "V11", f"name must be at most {MAX_NAME_LEN} characters, got {len(proc_name)}"))
        if "," in proc_name:
            errors.append(_fmt(label, "V11", f"name must not contain a comma: '{proc_name}'"))

    # V4: PID range (uniqueness is checked across rows)
    if isinstance(pid, int) and pid < 1:
        errors.append(_fmt(label, "V4", f"PID must be 1 or greater, got {pid}"))

    if is_root:
        # V5: shape of the root process
        if ppid == 0 and pid != ROOT_PID:
            errors.append(_fmt(label, "V5", f"only one root is allowed: ppid 0 is reserved for {ROOT_NAME} (PID {ROOT_PID})"))
        else:
            problems = []
            if ppid != 0:
                problems.append("ppid must be 0")
            if values["creation_time"] != 0:
                problems.append("creation_time must be 0")
            if proc_name != ROOT_NAME:
                problems.append(f"name must be '{ROOT_NAME}'")
            if any(raw.get(f, "") for f in ("burst_time", "io_start", "io_duration")):
                problems.append("burst_time and I/O fields must be empty")
            if problems:
                errors.append(_fmt(label, "V5", f"invalid root process (PID {ROOT_PID}): " + ", ".join(problems)))
        return values, errors

    # V8: burst time range
    burst = values["burst_time"]
    if isinstance(burst, int) and not 1 <= burst <= MAX_BURST:
        errors.append(_fmt(label, "V8", f"burst_time must be between 1 and {MAX_BURST}, got {burst}"))
        burst = None

    # V9 / V10: I/O fields
    has_start, has_duration = raw.get("io_start", "") != "", raw.get("io_duration", "") != ""
    if has_start != has_duration:
        errors.append(_fmt(label, "V9", "io_start and io_duration must both be set or both be empty"))
    elif has_start:
        io_start, io_duration = values["io_start"], values["io_duration"]
        if isinstance(io_start, int):
            if io_start < 1:
                errors.append(_fmt(label, "V10", f"io_start must be at least 1, got {io_start}"))
            elif isinstance(burst, int) and io_start >= burst:
                errors.append(_fmt(label, "V10", f"io_start must be less than burst_time ({burst}), got {io_start}"))
        if isinstance(io_duration, int) and not 1 <= io_duration <= MAX_IO:
            errors.append(_fmt(label, "V10", f"io_duration must be between 1 and {MAX_IO}, got {io_duration}"))

    return values, errors


def _validate(rows: list[Row], summary_label: str,
              row_errors_before: dict[int, str] | None = None) -> list[dict[str, int | str | None]]:
    """Validate a whole data set and return parsed values; raise ValidationError with every error."""
    errors: list[tuple[int, str]] = list((row_errors_before or {}).items())
    parsed: list[dict[str, int | str | None]] = []

    for index, (label, raw) in enumerate(rows):
        values, row_errors = _check_single_row(label, raw)
        parsed.append(values)
        errors.extend((index, message) for message in row_errors)

    # V4: unique PIDs (the later row is reported)
    first_index: dict[int, int] = {}
    for index, values in enumerate(parsed):
        pid = values["pid"]
        if not isinstance(pid, int) or pid < 1:
            continue
        if pid in first_index:
            errors.append((index, _fmt(rows[index][0], "V4", f"duplicate PID {pid}")))
        else:
            first_index[pid] = index

    # V5: exactly one root must exist
    if ROOT_PID not in first_index:
        errors.append((len(rows), _fmt(summary_label, "V5", f"no root process (PID {ROOT_PID}, ppid 0, name '{ROOT_NAME}')")))

    # V6 / V7: parent exists and is created earlier
    for index, values in enumerate(parsed):
        pid, ppid, created = values["pid"], values["ppid"], values["creation_time"]
        if not isinstance(ppid, int) or pid == ROOT_PID or ppid == 0:
            continue
        label = rows[index][0]
        if ppid == pid:
            errors.append((index, _fmt(label, "V6", f"process cannot be its own parent (PID {pid})")))
        elif ppid not in first_index:
            errors.append((index, _fmt(label, "V6", f"parent PID {ppid} does not exist")))
        else:
            parent_created = parsed[first_index[ppid]]["creation_time"]
            if isinstance(parent_created, int) and isinstance(created, int) and parent_created >= created:
                errors.append((index, _fmt(
                    label, "V7",
                    f"parent PID {ppid} is created at tick {parent_created}, "
                    f"so the child must be created later (got {created})",
                )))

    if errors:
        errors.sort(key=lambda item: item[0])
        raise ValidationError([message for _, message in errors])
    return parsed


def _read_csv(path: PathLike) -> tuple[list[Row], dict[int, str]]:
    """Read a CSV file into labelled raw rows; return them with per-row V1 width errors."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.reader(handle)
            records = [(reader.line_num, row) for row in reader]
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise ProcessError(f"Cannot read '{path}': {exc}") from exc

    records = [(line, row) for line, row in records if any(cell.strip() for cell in row)]
    if not records:
        raise ValidationError([_fmt("Line 1", "V1", "file is empty, expected header: " + ",".join(CSV_FIELDS))])

    header_line, header = records[0]
    columns = [cell.strip().lower() for cell in header]
    missing = [name for name in CSV_FIELDS if name not in columns]
    unexpected = [name for name in columns if name not in CSV_FIELDS]
    if missing or unexpected or len(columns) != len(CSV_FIELDS):
        details = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if unexpected:
            details.append("unexpected " + ", ".join(unexpected))
        if not details:
            details.append("duplicate column names")
        raise ValidationError([_fmt(f"Line {header_line}", "V1", "header must contain exactly the columns "
                                    + ",".join(CSV_FIELDS) + " (" + "; ".join(details) + ")")])

    rows: list[Row] = []
    width_errors: dict[int, str] = {}
    for line, cells in records[1:]:
        label = f"Line {line}"
        if len(cells) != len(columns):
            # Report V1, but pad/trim the row so its other problems are reported too.
            width_errors[len(rows)] = _fmt(label, "V1", f"expected {len(columns)} values, found {len(cells)}")
            cells = (cells + [""] * len(columns))[:len(columns)]
        rows.append((label, {column: cell.strip() for column, cell in zip(columns, cells)}))
    return rows, width_errors


def _raw_from_dict(data: dict, label: str) -> dict[str, str]:
    """Turn a form/data dict into raw text values, rejecting unknown fields (V1)."""
    unknown = sorted(str(key) for key in data if key not in CSV_FIELDS)
    if unknown:
        raise ValidationError([_fmt(label, "V1", f"unknown field(s): {', '.join(unknown)}")])
    return {key: "" if value is None else str(value).strip() for key, value in data.items()}


def _raw_from_process(process: Process) -> dict[str, str]:
    """Return the CSV fields of a process as text (ppid is the data parent, original_ppid)."""
    values = {
        "pid": process.pid,
        "ppid": process.original_ppid,
        "name": process.name,
        "creation_time": process.creation_time,
        "burst_time": process.burst_time,
        "io_start": process.io_start,
        "io_duration": process.io_duration,
    }
    return {key: "" if value is None else str(value) for key, value in values.items()}


def _make_process(values: dict[str, int | str | None]) -> Process:
    """Create a Process from validated values."""
    return Process(**{name: values[name] for name in CSV_FIELDS})


# --- Collection --------------------------------------------------------------
class ProcessManager:
    """The single authoritative collection of processes."""

    def __init__(self) -> None:
        """Start with no processes and editing unlocked."""
        self.processes: dict[int, Process] = {}
        self.locked: bool = False

    # -- internal helpers --
    def _require_unlocked(self, action: str) -> None:
        """Raise SimulationRunningError if the simulation has locked the data."""
        if self.locked:
            raise SimulationRunningError(f"Cannot {action} while the simulation is running. Press Reset first.")

    def _existing_rows(self) -> list[Row]:
        """Return the current processes as labelled raw rows."""
        return [(f"PID {p.pid}", _raw_from_process(p)) for p in self.processes.values()]

    def _sort(self) -> None:
        """Keep processes ordered by creation_time, then PID."""
        ordered = sorted(self.processes.values(), key=lambda p: (p.creation_time, p.pid))
        self.processes = {p.pid: p for p in ordered}

    # -- file operations --
    def load_processes(self, path: PathLike) -> None:
        """Read and validate a CSV file and replace all current data with it."""
        self._require_unlocked("load data")
        rows, width_errors = _read_csv(path)
        parsed = _validate(rows, "File", width_errors)
        self.processes = {}
        for values in parsed:
            process = _make_process(values)
            self.processes[process.pid] = process
        self._sort()

    def import_processes(self, path: PathLike) -> list[int]:
        """Validate a CSV file against the current data and add its records; return the new PIDs."""
        self._require_unlocked("import data")
        existing = self._existing_rows()
        rows, width_errors = _read_csv(path)
        offset = len(existing)
        parsed = _validate(existing + rows, "File", {offset + i: msg for i, msg in width_errors.items()})
        added = []
        for values in parsed[len(existing):]:
            process = _make_process(values)
            self.processes[process.pid] = process
            added.append(process.pid)
        self._sort()
        return sorted(added)

    def save_processes(self, path: PathLike) -> None:
        """Write only the CSV fields of every process to a file."""
        try:
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
                writer.writeheader()
                for process in sorted(self.processes.values(), key=lambda p: (p.creation_time, p.pid)):
                    writer.writerow(_raw_from_process(process))
        except OSError as exc:
            raise ProcessError(f"Cannot write '{path}': {exc}") from exc

    # -- editing (functions 1-3) --
    def add_process(self, data: dict) -> Process:
        """Validate a new process against the current data and add it."""
        self._require_unlocked("add a process")
        raw = _raw_from_dict(data, "Input")
        parsed = _validate(self._existing_rows() + [("Input", raw)], "Input")
        process = _make_process(parsed[-1])
        self.processes[process.pid] = process
        self._sort()
        return process

    def update_process(self, pid: int, changes: dict) -> Process:
        """Validate and apply field changes to a process; the PID cannot change."""
        self._require_unlocked("update a process")
        process = self.get_process(pid)
        raw_changes = _raw_from_dict(changes, "Input")
        if "pid" in raw_changes and raw_changes["pid"] != str(pid):
            raise ValidationError([_fmt("Input", "V4", f"PID cannot be changed ({pid} -> {raw_changes['pid']}); "
                                                       "remove the process and add it again")])
        merged = {**_raw_from_process(process), **raw_changes, "pid": str(pid)}
        rows = [("Input", merged) if p.pid == pid else (f"PID {p.pid}", _raw_from_process(p))
                for p in self.processes.values()]
        parsed = _validate(rows, "Input")
        values = parsed[list(self.processes).index(pid)]
        for name in CSV_FIELDS:
            setattr(process, name, values[name])
        process.original_ppid = process.ppid
        process.remaining_time = process.burst_time or 0
        self._sort()
        return process

    def remove_process(self, pid: int) -> list[int]:
        """Remove a process, re-parent its children to init and return their PIDs."""
        self._require_unlocked("remove a process")
        self.get_process(pid)
        if pid == ROOT_PID:
            raise ProtectedProcessError(f"{ROOT_NAME} (PID {ROOT_PID}) cannot be removed")
        children = self.get_children(pid)
        for child_pid in children:
            child = self.processes[child_pid]
            child.ppid = ROOT_PID
            child.original_ppid = ROOT_PID  # the old parent no longer exists in the data
        del self.processes[pid]
        return children

    # -- queries --
    def get_process(self, pid: int) -> Process:
        """Return the process with this PID or raise ProcessNotFoundError."""
        try:
            return self.processes[pid]
        except KeyError:
            raise ProcessNotFoundError(f"No process with PID {pid}") from None

    def get_children(self, pid: int) -> list[int]:
        """Return the PIDs of the current children of a process, sorted."""
        self.get_process(pid)
        return sorted(p.pid for p in self.processes.values() if p.ppid == pid)

    def get_tree(self) -> dict[int, list[int]]:
        """Return parent PID -> sorted child PIDs for every process."""
        tree: dict[int, list[int]] = {pid: [] for pid in sorted(self.processes)}
        for process in self.processes.values():
            if process.ppid in tree:
                tree[process.ppid].append(process.pid)
        for children in tree.values():
            children.sort()
        return tree

    def next_pid(self) -> int:
        """Return max(pid) + 1, or 1 when there are no processes."""
        return max(self.processes, default=0) + 1
