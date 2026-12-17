"""Tests for process_model.py: F1-F4, I1-I4 and the invalid/ files (owner: Canberk)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import process_model as pm  # noqa: E402

DATA = ROOT / "data"
HEADER = "pid,ppid,name,creation_time,burst_time,io_start,io_duration"

INVALID_FILES = {
    "bad_header.csv": "V1",
    "missing_name.csv": "V2",
    "text_in_number.csv": "V3",
    "duplicate_pid.csv": "V4",
    "two_roots.csv": "V5",
    "missing_parent.csv": "V6",
    "child_before_parent.csv": "V7",
    "bad_burst.csv": "V8",
    "half_io.csv": "V9",
    "io_too_late.csv": "V10",
}


def codes(error: pm.ValidationError) -> set[str]:
    """Return the set of rule codes (e.g. {'V4'}) in a ValidationError."""
    return {message.split("[", 1)[1].split("]", 1)[0] for message in error.errors}


class ModelTestCase(unittest.TestCase):
    """Base class: a manager loaded with trace_example.csv and a temp folder."""

    def setUp(self) -> None:
        """Load the 5-process example and create a temporary directory."""
        self.manager = pm.ProcessManager()
        self.manager.load_processes(DATA / "trace_example.csv")
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        """Remove the temporary directory."""
        self._tmp.cleanup()

    def write_csv(self, name: str, *rows: str) -> Path:
        """Write a CSV with the standard header and the given rows."""
        path = self.tmp / name
        path.write_text("\n".join((HEADER, *rows)) + "\n", encoding="utf-8")
        return path

    def valid(self, **overrides: object) -> dict:
        """Return valid data for a new child of gcc (PID 5), with overrides."""
        data = {"pid": 6, "ppid": 5, "name": "cc1", "creation_time": 7,
                "burst_time": 4, "io_start": 2, "io_duration": 3}
        data.update(overrides)
        return data


class FunctionalTests(ModelTestCase):
    """F1-F4 and other normal behaviour."""

    def test_f1_load_processes_csv(self) -> None:
        """F1: processes.csv loads 24 processes, all NotCreated, with the right tree."""
        manager = pm.ProcessManager()
        manager.load_processes(DATA / "processes.csv")
        self.assertEqual(len(manager.processes), 24)
        self.assertTrue(all(p.state == pm.NOT_CREATED for p in manager.processes.values()))
        self.assertEqual(manager.get_children(1), [2, 3, 4, 5, 8])
        self.assertEqual(manager.get_children(9), [10, 14, 15, 16, 20])
        self.assertEqual(manager.get_children(10), [11, 12, 13])
        self.assertEqual(manager.get_children(16), [17, 18, 19])
        self.assertEqual(manager.get_children(22), [23, 24])
        tree = manager.get_tree()
        self.assertEqual(sum(len(c) for c in tree.values()), 23)  # every process except init has a parent
        init = manager.get_process(1)
        self.assertIsNone(init.burst_time)
        self.assertEqual((init.ppid, init.name, init.creation_time), (0, "init", 0))

    def test_f1_processes_sorted_and_runtime_fields(self) -> None:
        """Loaded data is ordered by creation_time then PID and runtime fields start correctly."""
        manager = pm.ProcessManager()
        manager.load_processes(DATA / "processes.csv")
        keys = [(p.creation_time, p.pid) for p in manager.processes.values()]
        self.assertEqual(keys, sorted(keys))
        bash = manager.get_process(9)
        self.assertEqual((bash.remaining_time, bash.cpu_used, bash.original_ppid), (bash.burst_time, 0, 8))

    def test_f2_add_valid_process(self) -> None:
        """F2: a valid process is added with the right fields."""
        added = self.manager.add_process(self.valid())
        self.assertIs(self.manager.get_process(6), added)
        self.assertEqual((added.ppid, added.name, added.creation_time, added.burst_time), (5, "cc1", 7, 4))
        self.assertEqual((added.io_start, added.io_duration), (2, 3))
        self.assertEqual(added.state, pm.NOT_CREATED)
        self.assertEqual(added.remaining_time, 4)
        self.assertEqual(self.manager.get_children(5), [6])

    def test_f2_add_accepts_text_and_blank_io(self) -> None:
        """Form input as text with blank I/O fields is accepted and names are stripped."""
        added = self.manager.add_process({"pid": "6", "ppid": "2", "name": "  cron ",
                                          "creation_time": "4", "burst_time": "2",
                                          "io_start": "", "io_duration": None})
        self.assertEqual((added.name, added.io_start, added.io_duration), ("cron", None, None))

    def test_f3_update_burst_time(self) -> None:
        """F3: burst_time changes, PID stays the same."""
        updated = self.manager.update_process(4, {"burst_time": 6})
        self.assertEqual(updated.pid, 4)
        self.assertEqual(updated.burst_time, 6)
        self.assertEqual(updated.remaining_time, 6)
        self.assertIs(self.manager.get_process(4), updated)

    def test_f3_update_cannot_change_pid(self) -> None:
        """The PID cannot be changed by update_process."""
        with self.assertRaises(pm.ValidationError) as ctx:
            self.manager.update_process(4, {"pid": 40})
        self.assertEqual(codes(ctx.exception), {"V4"})
        self.assertIn(4, self.manager.processes)

    def test_f3_invalid_update_changes_nothing(self) -> None:
        """A rejected update leaves the process unchanged."""
        with self.assertRaises(pm.ValidationError):
            self.manager.update_process(4, {"burst_time": 99})
        self.assertEqual(self.manager.get_process(4).burst_time, 4)

    def test_f4_remove_process_with_children(self) -> None:
        """F4: removing a parent re-parents its children to init."""
        moved = self.manager.remove_process(3)  # login, parent of bash (4)
        self.assertEqual(moved, [4])
        self.assertNotIn(3, self.manager.processes)
        self.assertEqual(self.manager.get_process(4).ppid, pm.ROOT_PID)
        self.assertIn(4, self.manager.get_children(1))

    def test_remove_init_is_protected(self) -> None:
        """init cannot be removed."""
        with self.assertRaises(pm.ProtectedProcessError):
            self.manager.remove_process(1)

    def test_missing_pid_raises_not_found(self) -> None:
        """Unknown PIDs raise ProcessNotFoundError."""
        for call in (lambda: self.manager.get_process(99),
                     lambda: self.manager.remove_process(99),
                     lambda: self.manager.update_process(99, {"name": "x"})):
            with self.assertRaises(pm.ProcessNotFoundError):
                call()

    def test_next_pid(self) -> None:
        """next_pid returns max(pid) + 1."""
        self.assertEqual(self.manager.next_pid(), 6)
        self.assertEqual(pm.ProcessManager().next_pid(), 1)

    def test_save_and_reload_round_trip(self) -> None:
        """save_processes writes only CSV fields and the file loads back the same."""
        self.manager.add_process(self.valid())
        path = self.tmp / "saved.csv"
        self.manager.save_processes(path)
        self.assertEqual(path.read_text(encoding="utf-8").splitlines()[0], HEADER)
        reloaded = pm.ProcessManager()
        reloaded.load_processes(path)
        fields = lambda m: [[getattr(p, f) for f in pm.CSV_FIELDS] for p in m.processes.values()]
        self.assertEqual(fields(reloaded), fields(self.manager))

    def test_import_unseen_practice(self) -> None:
        """unseen_practice.csv imports into processes.csv and returns the new PIDs."""
        manager = pm.ProcessManager()
        manager.load_processes(DATA / "processes.csv")
        added = manager.import_processes(DATA / "unseen_practice.csv")
        self.assertEqual(added, [25, 26, 27, 28, 29])
        self.assertEqual(len(manager.processes), 29)

    def test_locked_manager_rejects_edits(self) -> None:
        """While locked, add/update/remove/load/import raise SimulationRunningError."""
        self.manager.locked = True
        path = DATA / "trace_example.csv"
        for call in (lambda: self.manager.add_process(self.valid()),
                     lambda: self.manager.update_process(4, {"burst_time": 3}),
                     lambda: self.manager.remove_process(4),
                     lambda: self.manager.load_processes(path),
                     lambda: self.manager.import_processes(path)):
            with self.assertRaises(pm.SimulationRunningError):
                call()
        self.assertEqual(len(self.manager.processes), 5)

    def test_all_errors_derive_from_process_error(self) -> None:
        """The UI can catch every model error with one except clause."""
        for cls in (pm.ValidationError, pm.ProcessNotFoundError,
                    pm.ProtectedProcessError, pm.SimulationRunningError):
            self.assertTrue(issubclass(cls, pm.ProcessError))


class InvalidInputTests(ModelTestCase):
    """I1-I4 and the other validation rules."""

    def test_i1_duplicate_pid_on_add(self) -> None:
        """I1: adding an existing PID fails with V4 and adds nothing."""
        with self.assertRaises(pm.ValidationError) as ctx:
            self.manager.add_process(self.valid(pid=3))
        self.assertEqual(codes(ctx.exception), {"V4"})
        self.assertEqual(self.manager.get_process(3).name, "login")
        self.assertEqual(len(self.manager.processes), 5)

    def test_i1_import_is_all_or_nothing(self) -> None:
        """I1: an import file with one duplicate PID adds none of its records."""
        path = self.write_csv("dup.csv", "6,5,cc1,7,4,,", "7,5,as,8,2,,", "2,1,logger,9,1,,")
        with self.assertRaises(pm.ValidationError) as ctx:
            self.manager.import_processes(path)
        self.assertEqual(ctx.exception.errors, ["Line 4 [V4]: duplicate PID 2"])
        self.assertEqual(sorted(self.manager.processes), [1, 2, 3, 4, 5])

    def test_i2_missing_parent(self) -> None:
        """I2: a PPID that does not exist fails with V6."""
        with self.assertRaises(pm.ValidationError) as ctx:
            self.manager.add_process(self.valid(ppid=42))
        self.assertEqual(codes(ctx.exception), {"V6"})

    def test_i3_bad_burst_time(self) -> None:
        """I3: burst_time 0 and -3 fail with V8, 'abc' fails with V3."""
        for burst, code in ((0, "V8"), (-3, "V8"), (pm.MAX_BURST + 1, "V8"), ("abc", "V3"), ("3.5", "V3")):
            with self.subTest(burst=burst):
                with self.assertRaises(pm.ValidationError) as ctx:
                    self.manager.add_process(self.valid(burst_time=burst, io_start=None, io_duration=None))
                self.assertEqual(codes(ctx.exception), {code})

    def test_i4_io_start_not_before_burst_end(self) -> None:
        """I4: io_start >= burst_time fails with V10."""
        for io_start in (4, 5):
            with self.subTest(io_start=io_start):
                with self.assertRaises(pm.ValidationError) as ctx:
                    self.manager.add_process(self.valid(burst_time=4, io_start=io_start))
                self.assertEqual(codes(ctx.exception), {"V10"})

    def test_invalid_files_fail_with_their_rule(self) -> None:
        """Every file in data/invalid/ is rejected with exactly its own rule code."""
        found = sorted(os.listdir(DATA / "invalid"))
        self.assertEqual(found, sorted(INVALID_FILES))
        for name, code in INVALID_FILES.items():
            with self.subTest(file=name):
                manager = pm.ProcessManager()
                with self.assertRaises(pm.ValidationError) as ctx:
                    manager.load_processes(DATA / "invalid" / name)
                self.assertEqual(codes(ctx.exception), {code})
                self.assertEqual(manager.processes, {})

    def test_failed_load_keeps_old_data(self) -> None:
        """A rejected load leaves the previously loaded data in place."""
        with self.assertRaises(pm.ValidationError):
            self.manager.load_processes(DATA / "invalid" / "duplicate_pid.csv")
        self.assertEqual(sorted(self.manager.processes), [1, 2, 3, 4, 5])

    def test_all_errors_reported_with_line_numbers(self) -> None:
        """All problems in a file are reported at once, in line order, in 'Line N [Vx]' form."""
        path = self.write_csv("many.csv", "1,0,init,0,,,", "2,1,a,1,0,,", "2,1,b,1,3,,", "4,9,c,2,3,1,")
        with self.assertRaises(pm.ValidationError) as ctx:
            pm.ProcessManager().load_processes(path)
        self.assertEqual(ctx.exception.errors, [
            f"Line 3 [V8]: burst_time must be between 1 and {pm.MAX_BURST}, got 0",
            "Line 4 [V4]: duplicate PID 2",
            "Line 5 [V9]: io_start and io_duration must both be set or both be empty",
            "Line 5 [V6]: parent PID 9 does not exist",
        ])

    def test_wrong_value_count_is_v1(self) -> None:
        """A row with the wrong number of values fails with V1."""
        path = self.write_csv("short.csv", "1,0,init,0,,,", "2,1,logger,1,3")
        with self.assertRaises(pm.ValidationError) as ctx:
            pm.ProcessManager().load_processes(path)
        self.assertEqual(codes(ctx.exception), {"V1"})

    def test_header_order_does_not_matter(self) -> None:
        """V1 accepts the seven columns in any order."""
        path = self.tmp / "reordered.csv"
        path.write_text("name,pid,ppid,creation_time,io_start,io_duration,burst_time\n"
                        "init,1,0,0,,,\nlogger,2,1,1,,,3\n", encoding="utf-8")
        manager = pm.ProcessManager()
        manager.load_processes(path)
        self.assertEqual(manager.get_process(2).burst_time, 3)

    def test_required_fields_v2(self) -> None:
        """V2: required fields cannot be empty; only init may omit burst_time."""
        for field in ("ppid", "name", "creation_time", "burst_time"):
            with self.subTest(field=field):
                with self.assertRaises(pm.ValidationError) as ctx:
                    self.manager.add_process(self.valid(**{field: "", "io_start": None, "io_duration": None}))
                self.assertIn("V2", codes(ctx.exception))

    def test_root_rules_v5(self) -> None:
        """V5: a file needs exactly one valid root, and import cannot add a second one."""
        no_root = self.write_csv("no_root.csv", "2,1,logger,1,3,,")
        bad_root = self.write_csv("bad_root.csv", "1,0,kernel,0,,,")
        for path in (no_root, bad_root):
            with self.subTest(file=path.name):
                with self.assertRaises(pm.ValidationError) as ctx:
                    pm.ProcessManager().load_processes(path)
                self.assertIn("V5", codes(ctx.exception))
        second_root = self.write_csv("root2.csv", "9,0,init,0,,,")
        with self.assertRaises(pm.ValidationError) as ctx:
            self.manager.import_processes(second_root)
        self.assertEqual(codes(ctx.exception), {"V5"})

    def test_parent_rules_v6_v7(self) -> None:
        """V6: a process cannot be its own parent. V7: the child must be created after its parent."""
        with self.assertRaises(pm.ValidationError) as ctx:
            self.manager.add_process(self.valid(ppid=6))
        self.assertEqual(codes(ctx.exception), {"V6"})
        with self.assertRaises(pm.ValidationError) as ctx:
            self.manager.add_process(self.valid(creation_time=6))  # gcc is also created at 6
        self.assertEqual(codes(ctx.exception), {"V7"})
        with self.assertRaises(pm.ValidationError) as ctx:
            self.manager.update_process(3, {"creation_time": 5})  # login after its child bash (3)
        self.assertEqual(codes(ctx.exception), {"V7"})

    def test_io_rules_v9_v10(self) -> None:
        """V9: I/O fields come in pairs. V10: they stay in range."""
        cases = [({"io_start": 2, "io_duration": None}, "V9"),
                 ({"io_start": 0, "io_duration": 2}, "V10"),
                 ({"io_start": 2, "io_duration": 0}, "V10"),
                 ({"io_start": 2, "io_duration": pm.MAX_IO + 1}, "V10")]
        for overrides, code in cases:
            with self.subTest(**overrides):
                with self.assertRaises(pm.ValidationError) as ctx:
                    self.manager.add_process(self.valid(**overrides))
                self.assertEqual(codes(ctx.exception), {code})

    def test_name_rules_v11(self) -> None:
        """V11: names are at most MAX_NAME_LEN characters and contain no comma."""
        for name in ("x" * (pm.MAX_NAME_LEN + 1), "a,b"):
            with self.subTest(name=name):
                with self.assertRaises(pm.ValidationError) as ctx:
                    self.manager.add_process(self.valid(name=name))
                self.assertEqual(codes(ctx.exception), {"V11"})

    def test_unknown_field_rejected(self) -> None:
        """Unknown keys in add/update data are rejected."""
        with self.assertRaises(pm.ValidationError):
            self.manager.add_process(self.valid(priority=3))


if __name__ == "__main__":
    unittest.main()
