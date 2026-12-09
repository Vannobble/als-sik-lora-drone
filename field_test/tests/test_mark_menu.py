"""Uji pemilihan sesi dan anotasi lapangan interaktif tanpa serial fisik."""

import importlib.util
import io
import json
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import read_events, write_json
from record import boot_id
from sessions import is_active, resolve_session
from mark import interactive

spec = importlib.util.spec_from_file_location("mark_cli", ROOT / "field_test.py")
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


class MarkMenuTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.active = self.session("20261027_220000_000000")

    def session(self, name, finished=False, stale=False):
        directory = self.root / name
        directory.mkdir()
        write_json(directory / "metadata.json", {
            "boot_id": boot_id(), "start_monotonic": time.monotonic() - (100 if stale else 1),
            "started_at": "2026-10-27T22:00:00+07:00"})
        (directory / "events.jsonl").touch()
        write_json(directory / "live.json", {"elapsed_s": 1, "heartbeat": {"status": "WAITING", "age_s": None}})
        if finished:
            write_json(directory / "summary.json", {"elapsed_s": 100})
        return directory

    def test_active_ignores_newer_finished_and_stale_sessions(self):
        self.session("20261028_000000_000000", finished=True)
        self.session("20261028_010000_000000", stale=True)
        self.assertEqual(resolve_session(root=self.root), self.active)
        self.assertEqual(resolve_session("latest", root=self.root).name, "20261028_010000_000000")
        self.assertEqual(resolve_session(self.active.name, root=self.root), self.active)
        self.assertEqual(resolve_session(str(self.active), root=self.root), self.active)

    def test_ambiguous_active_or_no_active_does_not_guess(self):
        other = self.session("20261027_230000_000000")
        with self.assertRaisesRegex(ValueError, "beberapa sesi aktif"):
            resolve_session(root=self.root)
        for directory in (other, self.active):
            write_json(directory / "summary.json", {"elapsed_s": 100})
        with self.assertRaisesRegex(ValueError, "Tidak ada sesi aktif"):
            resolve_session(root=self.root)

    def test_previous_boot_is_not_active(self):
        meta = json.loads((self.active / "metadata.json").read_text())
        meta["boot_id"] = "different-boot"
        write_json(self.active / "metadata.json", meta)
        self.assertFalse(is_active(self.active))

    def test_menu_point_move_and_new_point_reset_state(self):
        # Pilih normal secara eksplisit; perpindahan dan titik baru tidak mewarisinya.
        answers = ["2", "0", "2", "GCS diperbarui normal", "1", "", "2", "100", "", "", "0"]
        with patch("builtins.input", side_effect=answers), redirect_stdout(io.StringIO()):
            self.assertEqual(interactive(self.active), 0)
        events = read_events(self.active / "events.jsonl")
        self.assertEqual([(e["distance_m"], e["phase"], e["state"]) for e in events],
                         [(0, "hold", "usable"), (0, "move", "unknown"), (100, "hold", "unknown")])
        self.assertTrue(all(not e["retrospective"] for e in events))
        self.assertFalse((self.active / "summary.json").exists())

    def test_cli_menu_auto_selects_and_accepts_decimal_comma(self):
        with patch("sessions.data_directory", return_value=self.root), \
             patch("builtins.input", side_effect=["2", "nan", "-1", "12,5", "", "", "0"]), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["mark"]), 0)
        events = read_events(self.active / "events.jsonl")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["distance_m"], 12.5)
        self.assertEqual(events[0]["state"], "unknown")

    def test_cli_short_id_and_legacy_path_retroactive_marks(self):
        write_json(self.active / "summary.json", {"elapsed_s": 100})
        with patch("sessions.data_directory", return_value=self.root), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["mark", self.active.name, "--at", "10", "--distance", "100", "--note", "catatan waktu"]), 0)
            self.assertEqual(cli.main(["mark", str(self.active), "--at", "20", "--distance", "200", "--note", "catatan kedua"]), 0)
        self.assertEqual([e["distance_m"] for e in read_events(self.active / "events.jsonl")], [100, 200])

    def test_cancel_during_input_does_not_write_partial_mark(self):
        with patch("builtins.input", side_effect=["2", KeyboardInterrupt]), redirect_stdout(io.StringIO()):
            self.assertEqual(interactive(self.active), 0)
        self.assertEqual(read_events(self.active / "events.jsonl"), [])

    def test_session_ends_during_prompt_does_not_write(self):
        answers = iter(["2", "100", "", ""])
        def answer(prompt):
            value = next(answers)
            if prompt.startswith("Catatan"):
                write_json(self.active / "summary.json", {"elapsed_s": 100})
            return value
        with patch("builtins.input", side_effect=answer), redirect_stdout(io.StringIO()):
            self.assertEqual(interactive(self.active), 0)
        self.assertEqual(read_events(self.active / "events.jsonl"), [])


if __name__ == "__main__":
    unittest.main()
