import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from whatbroke import core
from whatbroke.ui import App, Capture


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.attributes("-alpha", 0)
        cls.errors = []
        cls.root.report_callback_exception = lambda *e: cls.errors.append(e)

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name).resolve()
        self.sample = self.folder / "demo.ini"
        self.sample.write_text("a")
        self.app = App(self.root, self.folder)
        self.root.update()

    def tearDown(self):
        self.root.update()
        for widget in self.root.winfo_children():
            widget.destroy()
        self.assertEqual(self.errors, [])

    def capture(self, note):
        dialog = Capture(self.app)
        dialog.attributes("-alpha", 0)
        dialog.add([str(self.sample)] * 2)
        self.assertEqual(dialog.files.size(), 1)
        dialog.note.insert(0, note)
        dialog.submit.invoke()
        deadline = time.monotonic() + 40
        while self.app.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.02)
        self.root.update()
        self.assertFalse(self.app.busy)

    def test_real_roundtrip(self):
        self.assertFalse(self.app.items)
        self.capture("До")
        self.assertIn("SHA-256", self.app.help)
        self.sample.write_text("b")
        self.capture("После")
        self.assertEqual(self.app.rows[0].kind, "Содержимое")
        self.assertIn("SHA-256", self.app.detail.get("1.0", "end"))
        self.assertEqual(self.app.detail["state"], "disabled")
        self.assertEqual(self.sample.read_text(), "b")
        self.app.refresh()
        self.assertEqual(self.app.paths, [str(self.sample)])

    def test_cancel(self):
        self.app.paths = [str(self.sample)]
        dialog = Capture(self.app)
        dialog.files.selection_set(0)
        dialog.remove()
        self.assertEqual(dialog.files.size(), 0)
        dialog.destroy()
        self.assertEqual(self.app.paths, [str(self.sample)])
        self.assertEqual(core.history(self.folder), ([], 0))

    def test_timeline_and_search(self):
        for i in range(3):
            with patch.object(core, "collect", return_value=({"Switch": str(i)}, "pkg", {"pkg": "1"})):
                s = core.snapshot([], f"Test {i}")
                s["time"] = f"2026-02-01T00:00:0{i}+00:00"
                core.save(self.folder, s)
        self.app.refresh()
        self.app.first.current(0)
        self.app.compare()
        self.assertEqual(self.app.rows[0].new, "2")
        self.app.query.set("SWITCH")
        self.assertEqual(len(self.app.tree.get_children()), 1)
        self.app.query.set("nothing")
        self.assertFalse(self.app.tree.get_children())
        table = self.app.timeline()
        table.winfo_toplevel().attributes("-alpha", 0)
        self.root.update()
        table.selection_set("1")
        self.app.timeline_apply.invoke()
        self.root.update()
        self.assertEqual(self.app.last.current(), 1)
        self.app.first.current(2)
        self.app.compare()
        self.assertIn("ранний", self.app.message)

    def test_large_table(self):
        with patch.object(core, "collect", return_value=({}, "pkg", {"pkg": "1"})):
            a = core.snapshot([], "A")
        b = dict(a, updates={str(i): "1" for i in range(1500)}, time="2099-01-01T00:00:00Z")
        core.save(self.folder, a)
        core.save(self.folder, b)
        self.root.geometry("820x560")
        self.app.refresh()
        self.root.update()
        self.assertEqual(len(self.app.tree.get_children()), 1501)
        self.assertGreater(self.app.tree.winfo_height(), 80)
        self.app.query.set("1499")
        self.root.update()
        self.assertEqual(len(self.app.tree.get_children()), 1)
