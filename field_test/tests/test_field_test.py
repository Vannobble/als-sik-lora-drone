"""Uji kontrak penting: parser, serial pasif, label tanpa sampel, dan fitting terpisah."""

import csv
import io
import json
import os
import pty
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from argparse import Namespace
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analyze import evaluate, load_session, run as analyze
from common import FIELDS, PARAMETERS, percentile, radio_values, read_events, write_json
from mark import run as mark
from record import PassiveParser, SessionWriter

spec = importlib.util.spec_from_file_location("field_cli", ROOT / "field_test.py")
field_cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(field_cli)


class SavedSettingsTests(unittest.TestCase):
    def test_no_arguments_starts_record_with_saved_settings(self):
        with patch("record.run", return_value=0) as recorder:
            self.assertEqual(field_cli.main([]), 0)
        args = recorder.call_args.args[0]
        self.assertEqual(args.port, "/dev/serial0")
        self.assertEqual(args.baud, 57600)
        self.assertEqual(args.config_id, "sik433-v2")
        self.assertEqual(args.local_side, "uav")
        self.assertEqual(Path(args.outdir), ROOT / "data")
        self.assertIsNone(args.duration)

    def test_explicit_arguments_override_saved_values(self):
        with patch("record.run", return_value=0) as recorder:
            field_cli.main(["record", "--baud", "115200", "--run", "2"])
        self.assertEqual(recorder.call_args.args[0].baud, 115200)
        self.assertEqual(recorder.call_args.args[0].run, 2)


def make_session(path, day="2026-10-15", critical=True):
    path.mkdir()
    write_json(path / "metadata.json", {
        "schema_version": 1, "config_id": "TEST_ONLY", "day": day, "run": 1,
        "radio_type": "RADIO_STATUS", "local_side": "unknown",
        "units": {"rssi": "raw", "remrssi": "raw", "snr_local": "raw_difference",
                  "snr_remote": "raw_difference"}})
    write_json(path / "summary.json", {"elapsed_s": 40, "error": None})
    events = [{"elapsed_s": 0, "distance_m": 100, "state": "usable", "phase": "hold", "note": "fixture"},
              {"elapsed_s": 15, "distance_m": 500, "state": "critical" if critical else "unknown",
               "phase": "hold", "note": "fixture"},
              {"elapsed_s": 30, "distance_m": 500, "state": "lost", "phase": "hold", "note": "fixture"}]
    (path / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    with (path / "samples.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for elapsed in (*range(1, 11), *range(16, 26)):
            rssi = 100 if elapsed < 15 else 40
            writer.writerow({"elapsed_s": elapsed, "epoch": elapsed, "sysid": 51, "compid": 68,
                             "message_type": "RADIO_STATUS", **radio_values({"rssi": rssi,
                             "remrssi": rssi + 5, "noise": 20, "remnoise": 25})})


def analysis_args(train, out, validation=()):
    return Namespace(sessions=[str(p) for p in train], validation=[str(p) for p in validation],
                     outdir=str(out), settle_seconds=0, min_samples=5,
                     critical_percentile=95, plot=False)


class ProtocolTests(unittest.TestCase):
    def test_raw_and_estimated_units_are_not_confused(self):
        result = radio_values({"rssi": 139, "noise": 76, "remrssi": 167, "remnoise": 50})
        self.assertEqual(result["snr_local"], 63)
        self.assertAlmostEqual(result["snr_local_est_db"], 63 / 1.9)
        self.assertEqual(result["snr_remote"], 117)
        with self.assertRaises(ValueError):
            radio_values({"rssi": float("nan"), "noise": 1, "remrssi": 1, "remnoise": 1})

    def test_parser_reads_v1_v2_and_resynchronizes_after_garbage(self):
        from pymavlink.dialects.v10 import ardupilotmega as v1
        from pymavlink.dialects.v20 import ardupilotmega as v2
        raw = b"not mavlink"
        for module in (v1, v2):
            encoder = module.MAVLink(None, srcSystem=51, srcComponent=68)
            raw += encoder.radio_status_encode(139, 167, 94, 76, 50, 0, 0).pack(encoder)
        messages = list(PassiveParser().feed(raw))
        radio = [m for m in messages if m.get_type() == "RADIO_STATUS"]
        self.assertEqual(len(radio), 2)
        self.assertEqual([(m.get_srcSystem(), m.rssi) for m in radio], [(51, 139), (51, 139)])

    def test_does_not_double_count_radio_or_mix_senders(self):
        from pymavlink.dialects.v20 import ardupilotmega as mav
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
            writer = SessionWriter(Path(temp), stack, "RADIO_STATUS")
            for source in (51, 52):
                encoder = mav.MAVLink(None, srcSystem=source, srcComponent=68)
                for kind in ("radio_encode", "radio_status_encode"):
                    encoded = getattr(encoder, kind)(139, 167, 94, 76, 50, 0, 0).pack(encoder)
                    for msg in PassiveParser().feed(encoded):
                        writer.accept(msg, 100, 1)
            self.assertEqual(writer.samples, 1)
            self.assertEqual(writer.counts["RADIO_STATUS"], 2)
            self.assertEqual(writer.counts["RADIO"], 2)
            self.assertEqual(writer.source, (51, 68))


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_lost_without_radio_preserves_duration_and_does_not_invent_zero(self):
        path = self.root / "session"
        make_session(path)
        session = load_session(path, 0)
        self.assertEqual(len(session["rows"]), 20)
        lost = session["segments"][-1]
        self.assertEqual(lost["state"], "lost")
        self.assertEqual(lost["duration_s"], 10)
        self.assertEqual(lost["rows"], [])

    def test_fit_uses_critical_training_not_lost_or_validation(self):
        train, validation = self.root / "train", self.root / "validation"
        make_session(train)
        make_session(validation, "2026-10-16")
        # Validation critical values intentionally different, must not affect floors.
        path = validation / "samples.csv"
        with path.open(newline="") as stream:
            records = list(csv.DictReader(stream))
        for record in records:
            if float(record["elapsed_s"]) >= 15:
                record.update(radio_values({"rssi": 200, "remrssi": 205, "noise": 20, "remnoise": 25}))
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(records)
        out = self.root / "out"
        args = analysis_args([train], out, [validation])
        args.plot = True
        with redirect_stdout(io.StringIO()):
            analyze(args)
        report = json.loads((out / "analysis.json").read_text())
        self.assertEqual(report["floors"], {"rssi": 40, "remrssi": 45, "snr_local": 20, "snr_remote": 20})
        self.assertEqual(report["training_evaluation"]["OR"]["critical_trigger_fraction"], 1)
        self.assertEqual(report["validation_evaluation"]["OR"]["critical_trigger_fraction"], 0)
        with (out / "points.csv").open(newline="") as stream:
            points = list(csv.DictReader(stream))
        self.assertEqual(points[2]["radio_samples"], "0")
        self.assertEqual(points[2]["rssi_min"], "")
        self.assertTrue((out / "timeline_01.png").stat().st_size > 0)
        self.assertTrue((out / "timeline_02.png").stat().st_size > 0)

    def test_unknown_only_refuses_candidate_but_writes_report(self):
        train = self.root / "train"
        make_session(train, critical=False)
        out = self.root / "out"
        with redirect_stdout(io.StringIO()):
            analyze(analysis_args([train], out))
        self.assertFalse((out / "hard_floor_candidate.json").exists())
        self.assertEqual(json.loads((out / "analysis.json").read_text())["status"], "insufficient_labels")

    def test_reject_same_day_validation_and_mixed_units(self):
        train, validation = self.root / "train", self.root / "val"
        make_session(train)
        make_session(validation)
        with self.assertRaisesRegex(ValueError, "hari berbeda"):
            analyze(analysis_args([train], self.root / "out", [validation]))
        meta = json.loads((validation / "metadata.json").read_text())
        meta["units"]["snr_local"] = "dB"
        write_json(validation / "metadata.json", meta)
        with self.assertRaisesRegex(ValueError, "satuan"):
            analyze(analysis_args([train], self.root / "out", [validation]))

    def test_settling_and_move_excluded(self):
        train = self.root / "train"
        make_session(train)
        events = read_events(train / "events.jsonl")
        events[1]["phase"] = "move"
        (train / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        session = load_session(train, 3)
        self.assertEqual(len(session["rows"]), 8)
        self.assertEqual(session["excluded"], {"settling_after_mark": 2, "moving": 10})

    def test_retroactive_marks_preserve_audit_and_reset_state_on_distance_change(self):
        train = self.root / "train"
        make_session(train)
        args = Namespace(session=str(train), at=12, distance=300, state=None, phase="hold", note="new point")
        with redirect_stdout(io.StringIO()):
            mark(args)
        events = read_events(train / "events.jsonl")
        self.assertEqual(len(events), 4)
        self.assertEqual(events[1]["state"], "unknown")
        self.assertTrue(events[1]["retrospective"])
        args.at = 41
        with self.assertRaisesRegex(ValueError, "luar durasi"):
            mark(args)

    def test_fraction_is_not_number_of_switches_and_majority_is_three_of_four(self):
        rows = []
        for n, flags in enumerate(((1, 1, 0, 0), (1, 1, 1, 0), (1, 1, 1, 0), (0, 0, 0, 0), (1, 1, 1, 0))):
            rows.append({**dict(zip(PARAMETERS, [0 if flag else 100 for flag in flags])),
                         "state": "usable", "path": "test", "segment": 0})
        result = evaluate(rows, dict.fromkeys(PARAMETERS, 50))
        self.assertEqual(result["MAJORITY"]["usable_triggered"], 3)
        self.assertEqual(result["MAJORITY"]["usable_trigger_episodes"], 2)
        self.assertEqual(result["AND"]["usable_triggered"], 0)
        self.assertAlmostEqual(percentile([0, 10], 95), 9.5)


class SerialIntegrationTests(unittest.TestCase):
    def test_real_cli_on_pseudoterminal_never_transmits_and_stops_cleanly(self):
        from pymavlink.dialects.v20 import ardupilotmega as mav
        with tempfile.TemporaryDirectory() as temp:
            master_fd, slave_fd = pty.openpty()
            process = None
            done = threading.Event()
            try:
                encoder = mav.MAVLink(None, srcSystem=51, srcComponent=68)
                packet = encoder.radio_status_encode(139, 167, 94, 76, 50, 0, 0).pack(encoder)
                process = subprocess.Popen([
                    sys.executable, str(ROOT / "field_test.py"), "record", "--port", os.ttyname(slave_fd),
                    "--config-id", "SYNTHETIC_PTY_TEST", "--outdir", temp,
                    "--duration", "2", "--status-interval", "0.2"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                deadline = time.monotonic() + 5
                sessions = []
                while time.monotonic() < deadline:
                    sessions = list(Path(temp).glob("*/metadata.json"))
                    if sessions:
                        break
                    time.sleep(0.02)
                self.assertTrue(sessions, "recorder did not create metadata")

                def send():
                    while not done.is_set():
                        os.write(master_fd, packet)
                        done.wait(0.1)

                thread = threading.Thread(target=send)
                thread.start()
                try:
                    stdout, stderr = process.communicate(timeout=6)
                finally:
                    done.set()
                    thread.join(timeout=2)
                self.assertEqual(process.returncode, 0, stdout + stderr)
                directory = sessions[0].parent
                summary = json.loads((directory / "summary.json").read_text())
                self.assertGreater(summary["samples"], 3)
                self.assertIsNone(summary["error"])
                self.assertEqual(summary["selected_source"], [51, 68])
                self.assertTrue((directory / "serial.bin").stat().st_size > 0)
                # Tidak ada byte keluar dari recorder ke ujung pseudo-radio.
                os.set_blocking(master_fd, False)
                with self.assertRaises(BlockingIOError):
                    os.read(master_fd, 1024)
            finally:
                done.set()
                if process is not None and process.poll() is None:
                    process.kill()
                    process.communicate()
                os.close(master_fd)
                os.close(slave_fd)


if __name__ == "__main__":
    unittest.main()
