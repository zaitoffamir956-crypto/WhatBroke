import copy

import os

import plistlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from whatbroke import collectors, core


class Storage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.path = self.folder / "файл [1].txt"
        self.path.write_bytes(b"abc")
        with patch.object(core, "collect", return_value=({"Switch": "0"}, "sample", {"A": "1"})):
            self.a = core.snapshot([self.path, self.path], "До")
        self.b = copy.deepcopy(self.a)

    def rows(self):
        return list(core.compare(self.a, self.b))

    def test_identical(self):
        self.assertEqual(len(self.a["files"]), 1)
        self.assertEqual(self.rows(), [])

    def test_hash(self):
        self.assertEqual(self.a["files"][str(self.path)]["hash"],
                         "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_private_content(self):
        self.path.write_text("PRIVATE_CONTENT_NOT_TO_STORE")
        self.b["files"][str(self.path)] = core.read_file(self.path)
        target = core.save(self.folder, self.b)
        self.assertNotIn("PRIVATE_CONTENT", target.read_text())
        self.assertEqual(self.rows()[0].kind, "Содержимое")
        self.assertEqual(self.path.read_text(), "PRIVATE_CONTENT_NOT_TO_STORE")

    def test_timestamp(self):
        self.b["files"][str(self.path)]["mtime"] = "2020-01-01T00:00:00+00:00"
        self.assertEqual(self.rows()[0].kind, "Только дата")

    def test_missing(self):
        self.path.unlink()
        self.b["files"][str(self.path)] = core.read_file(self.path)
        self.assertEqual(self.rows()[0].kind, "Исчез")
        self.assertEqual(next(core.compare(self.b, self.a)).kind, "Появился")

    def test_scope(self):
        self.b["files"].clear()
        self.assertEqual(self.rows()[0].kind, core.SCOPE)

    def test_unreadable(self):
        with patch.object(Path, "open", side_effect=PermissionError):
            self.b["files"][str(self.path)] = core.read_file(self.path)
        self.assertEqual(self.rows()[0].kind, core.UNKNOWN)

    def test_directory(self):
        self.assertEqual(core.read_file(self.folder)["state"], "unknown")

    def test_bad_path(self):
        self.assertEqual(core.read_file("../sample")["state"], "unknown")

    def test_absent_file_in_both(self):
        self.a["files"][str(self.path)] = {"state": "missing"}
        self.b["files"][str(self.path)] = {"state": "missing"}
        self.assertEqual(self.rows(), [])

    def test_setting(self):
        self.b["settings"]["Switch"] = "1"
        self.assertEqual((self.rows()[0].old, self.rows()[0].new), ("Выкл.", "Вкл."))
        self.b["settings"]["Switch"] = None
        self.assertEqual(self.rows()[0].kind, core.UNKNOWN)

    def test_missing_updates(self):
        self.b["updates"] = None
        self.assertEqual([r.kind for r in self.rows()], [core.UNKNOWN])

    def test_different_providers(self):
        self.b.update(source="other", updates={"B": "2"})
        self.assertEqual([r.kind for r in self.rows()], [core.UNKNOWN])

    def test_packages(self):
        self.b["updates"] = {"A": "2", "B": "1"}
        self.assertEqual([(r.old, r.new) for r in self.rows()], [("1", "2"), ("Нет в списке", "1")])
        self.assertEqual(list(core.compare(self.b, self.a))[1].new, "Нет в списке")

    def test_history(self):
        self.b["time"] = "2010-03-01T10:00:00+02:00"
        core.save(self.folder, self.a)
        core.save(self.folder, self.b)
        (self.folder / "bad.json").write_text("{")
        (self.folder / "wrong.json").write_text("[]")
        core.save(self.folder, dict(self.a, files=None))
        self.assertEqual(core.history(self.folder), ([self.b, self.a], 3))

    def test_legacy(self):
        old = dict(Version=1, Time="2026-01-01T12:00:00.1234567Z", Start=self.a["start"],
                   Files=[dict(Path="C:\\Demo\\a.txt", State="Present", Bytes=3,
                               Hash="A"*64, Modified=self.a["start"])],
                   Settings=[dict(Name="Switch", Value="0")], Note="До",
                   Updates=["KB001"], UpdateStatus="OK")
        result = core.parse(old)
        self.assertEqual(result["files"]["C:\\Demo\\a.txt"]["hash"], "a"*64)
        self.assertEqual(result["updates"], {"KB001": "Установлено"})

    def test_atomic_write_failure(self):
        with patch.object(Path, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                core.save(self.folder, self.a)
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_override(self):
        with patch.dict(os.environ, WHATBROKE_DATA=str(self.folder)):
            self.assertEqual(core.data_dir(), self.folder)


class Providers(unittest.TestCase):
    def test_current_os(self):
        settings, source, updates = collectors.collect()
        self.assertTrue(settings and source)
        self.assertTrue(updates is None or isinstance(updates, dict))

    def test_macos_binary_and_xml(self):
        data = [{"displayName": "Example", "displayVersion": v} for v in ("1", "2")]
        for fmt in (plistlib.FMT_BINARY, plistlib.FMT_XML):
            with patch.object(Path, "read_bytes", return_value=plistlib.dumps(data, fmt=fmt)), \
                    patch.object(collectors, "command", return_value="1"):
                s, _, u = collectors.macos()
                self.assertEqual(u, {"Example": "2"})
                self.assertEqual(s["Скрывать Dock"], "1")

    def test_damaged_plist(self):
        with patch.object(Path, "read_bytes", return_value=b"<?xml broken"), \
                patch.object(collectors, "command", return_value=None):
            self.assertIsNone(collectors.macos()[2])

    def test_linux_providers(self):
        for provider, command, output in (
            ("dpkg", "dpkg-query", "installed test 1\nconfig-files old 2"),
            ("rpm", "rpm", "test 1"), ("pacman", "pacman", "test 1")
        ):
            def run(exe, *args):
                return output if exe.endswith("/" + command) else None
            with patch.object(collectors, "command", side_effect=run), \
                    patch.object(Path, "read_text", return_value="0\n"):
                settings, source, updates = collectors.linux()
                self.assertEqual((source, updates), (provider, {"test": "1"}))
                self.assertEqual(settings["Пересылка IPv4"], "0")

    def test_no_linux_packages(self):
        with patch.object(collectors, "command", return_value=None), \
                patch.object(Path, "read_text", side_effect=OSError):
            self.assertIsNone(collectors.linux()[2])

    def test_timeout(self):
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 1)):
            self.assertIsNone(collectors.command("test"))
