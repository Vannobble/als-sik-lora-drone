"""Timeout dan pemulihan memakai clock sintetis serta serial virtual, tanpa hardware."""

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
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common import FIELDS, radio_values, read_events
from heartbeat import HeartbeatMonitor
from record import PassiveParser, SessionWriter
from analyze import load_session, run as analyze
from test_field_test import make_session, analysis_args, field_cli

GCS = {"mavpackettype": "HEARTBEAT", "type": 6, "autopilot": 8,
       "base_mode": 0, "custom_mode": 0, "system_status": 0, "mavlink_version": 3}


class HeartbeatTests(unittest.TestCase):
    def test_never_connected_is_waiting_not_lost(self):
        monitor = HeartbeatMonitor()
        self.assertEqual(monitor.advance(1000), [])
        state = monitor.snapshot(1000)
        self.assertEqual(state["status"], "WAITING")
        self.assertIsNone(state["age_s"])
        self.assertEqual(state["loss_episodes"], 0)

    def test_exact_five_seconds_and_recovery_are_preserved(self):
        monitor = HeartbeatMonitor()
        first = monitor.observe((255, 190), 1, GCS, 1.0)
        self.assertEqual(first["events"][0]["event"], "HEARTBEAT_CONNECTED")
        self.assertEqual(monitor.advance(5.999), [])
        lost = monitor.advance(6.0)[0]
        self.assertEqual(lost["event"], "HEARTBEAT_LOST")
        self.assertEqual(lost["effective_elapsed_s"], 6.0)
        self.assertEqual(lost["observed_delay_s"], 0)
        self.assertEqual(monitor.advance(6.5), [])
        recovery = monitor.observe((255, 190), 2, GCS, 7.0)
        self.assertEqual(recovery["events"][0]["event"], "HEARTBEAT_RECOVERED")
        self.assertEqual(recovery["interval_s"], 6.0)
        self.assertEqual(monitor.snapshot(7)["status"], "CONNECTED")
        self.assertEqual(monitor.snapshot(7)["loss_episodes"], 1)

    def test_late_arrival_does_not_erase_timeout(self):
        monitor = HeartbeatMonitor()
        monitor.observe((255, 190), 1, GCS, 0)
        result = monitor.observe((255, 190), 2, GCS, 5.2)
        self.assertEqual([e["event"] for e in result["events"]],
                         ["HEARTBEAT_LOST", "HEARTBEAT_RECOVERED"])
        self.assertAlmostEqual(result["events"][0]["observed_delay_s"], 0.2)

    def test_other_components_and_gcs_sources_cannot_keep_link_alive(self):
        monitor = HeartbeatMonitor()
        monitor.observe((255, 190), 1, GCS, 0)
        local = monitor.observe((1, 1), 2, {**GCS, "type": 2, "autopilot": 3}, 4)
        other = monitor.observe((254, 190), 2, GCS, 5)
        self.assertFalse(local["accepted"])
        self.assertFalse(other["accepted"])
        self.assertEqual(other["events"][0]["event"], "HEARTBEAT_LOST")
        self.assertEqual(monitor.snapshot(5)["ignored_messages"], 2)

    def test_duplicates_are_archivable_but_do_not_reset_timer(self):
        monitor = HeartbeatMonitor()
        monitor.observe((255, 190), 3, GCS, 0)
        duplicate = monitor.observe((255, 190), 3, GCS, 0.1)
        self.assertTrue(duplicate["duplicate"])
        self.assertFalse(duplicate["accepted"])
        self.assertEqual(monitor.snapshot(0.1)["last_heartbeat_elapsed_s"], 0)
        self.assertEqual(monitor.advance(5)[0]["event"], "HEARTBEAT_LOST")

    def test_different_sequence_is_accepted_and_wrap_is_supported(self):
        monitor = HeartbeatMonitor()
        monitor.observe((255, 190), 255, GCS, 0)
        result = monitor.observe((255, 190), 0, GCS, 0.1)
        self.assertTrue(result["accepted"])
        self.assertFalse(result["duplicate"])

    def test_auto_source_locks_only_to_valid_gcs_type(self):
        monitor = HeartbeatMonitor(source=None)
        monitor.observe((1, 1), 0, {**GCS, "type": 2, "autopilot": 3}, 0)
        self.assertIsNone(monitor.source)
        monitor.observe((42, 190), 0, GCS, 1)
        self.assertEqual(monitor.source, (42, 190))
        self.assertFalse(monitor.observe((255, 190), 1, GCS, 2)["accepted"])

    def test_disabled_duplicate_window_accepts_same_frame(self):
        monitor = HeartbeatMonitor(duplicate_window_s=0)
        monitor.observe((255, 190), 0, GCS, 1)
        self.assertTrue(monitor.observe((255, 190), 0, GCS, 1)["accepted"])


class RecorderValidityTests(unittest.TestCase):
    def test_invalid_raw_is_saved_without_fake_snr(self):
        from pymavlink.dialects.v20 import ardupilotmega as mav
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            encoder = mav.MAVLink(None, srcSystem=51, srcComponent=68)
            with ExitStack() as stack, redirect_stdout(io.StringIO()):
                writer = SessionWriter(directory, stack, "RADIO_STATUS")
                for i, rssi in enumerate((139, 255), 1):
                    raw = encoder.radio_status_encode(rssi, 167, 94, 76, 50, 0, 0).pack(encoder)
                    for msg in PassiveParser().feed(raw):
                        writer.accept(msg, 100 + i, i)
                writer.flush()
                state = writer.summary(2)
                self.assertEqual(state["samples"], 2)
                self.assertEqual(state["valid_radio_samples"], 1)
                self.assertEqual(state["invalid_radio"], 1)
            with (directory / "samples.csv").open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[1]["rssi"], "255")
            self.assertEqual(rows[1]["valid_radio"], "0")
            self.assertEqual(rows[1]["snr_local"], "")
            self.assertIn("255", rows[1]["invalid_reason"])
            records = [json.loads(s) for s in (directory / "mavlink.jsonl").read_text().splitlines()]
            self.assertEqual(records[1]["data"]["rssi"], 255)
            self.assertIn("sequence", records[1])

    def test_each_sentinel_field_is_invalid_but_zero_is_not(self):
        data = {"rssi": 0, "remrssi": 1, "noise": 0, "remnoise": 0}
        self.assertEqual(radio_values(data)["snr_local"], 0)
        for field in data:
            with self.subTest(field=field), self.assertRaises(ValueError):
                radio_values({**data, field: 255})

    def test_analysis_skips_new_and_legacy_invalid_samples(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "session"
            make_session(directory)
            path = directory / "samples.csv"
            with path.open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            # Satu invalid baru dengan turunan kosong, satu invalid lama tanpa flag.
            rows[0].update({"valid_radio": "0", "rssi": "255", "snr_local": ""})
            rows[1].update({"rssi": "255"})
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            session = load_session(directory, 0)
            self.assertEqual(len(session["rows"]), 18)
            self.assertEqual(session["excluded"]["invalid_radio"], 2)
            with redirect_stdout(io.StringIO()):
                analyze(analysis_args([directory], Path(temp) / "report"))
            result = json.loads((Path(temp) / "report" / "analysis.json").read_text())
            self.assertEqual(result["floors"]["rssi"], 40)

    def test_heartbeat_events_do_not_become_manual_training_labels(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "session"
            make_session(directory, critical=False)
            hb_events = [{"event": "HEARTBEAT_LOST", "elapsed_s": 20,
                          "effective_elapsed_s": 19.9},
                         {"event": "HEARTBEAT_RECOVERED", "elapsed_s": 21,
                          "effective_elapsed_s": 21}]
            (directory / "heartbeat_events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in hb_events))
            with redirect_stdout(io.StringIO()):
                analyze(analysis_args([directory], Path(temp) / "report"))
            result = json.loads((Path(temp) / "report" / "analysis.json").read_text())
            self.assertIsNone(result["floors"])
            self.assertEqual(len(result["sessions"][0]["heartbeat_events"]), 2)


class HeartbeatSettingsTests(unittest.TestCase):
    def test_saved_heartbeat_source_and_auto_override(self):
        with patch("record.run", return_value=0) as recorder:
            field_cli.main([])
        args = recorder.call_args.args[0]
        self.assertEqual(args.heartbeat_source, (255, 190))
        self.assertEqual(args.heartbeat_timeout, 5)
        with patch("record.run", return_value=0) as recorder:
            field_cli.main(["record", "--heartbeat-source", "auto"])
        self.assertIsNone(recorder.call_args.args[0].heartbeat_source)


class HeartbeatSerialTests(unittest.TestCase):
    def run_virtual_recording(self, silent_after_first=False):
        from pymavlink.dialects.v20 import ardupilotmega as mav
        with tempfile.TemporaryDirectory() as temp:
            master, slave = pty.openpty()
            done = threading.Event()
            process = thread = None
            try:
                process = subprocess.Popen([
                    sys.executable, str(ROOT / "field_test.py"), "record", "--port", os.ttyname(slave),
                    "--config-id", "PTY_HEARTBEAT_TEST", "--outdir", temp,
                    "--duration", "0.9" if silent_after_first else "2.2",
                    "--heartbeat-timeout", "0.35", "--heartbeat-duplicate-window", "0.05",
                    "--status-interval", "0.2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                deadline = time.monotonic() + 5
                paths = []
                while time.monotonic() < deadline:
                    paths = list(Path(temp).glob("*/metadata.json"))
                    if paths:
                        break
                    time.sleep(0.02)
                self.assertTrue(paths)
                directory = paths[0].parent

                def send():
                    gcs = mav.MAVLink(None, srcSystem=255, srcComponent=190)
                    local = mav.MAVLink(None, srcSystem=1, srcComponent=1)
                    radio = mav.MAVLink(None, srcSystem=51, srcComponent=68)
                    begin = time.monotonic()
                    seq = 0
                    while not done.is_set():
                        elapsed = time.monotonic() - begin
                        if silent_after_first or elapsed < 0.2 or elapsed >= 1.2:
                            gcs.seq = seq % 256
                            packet = gcs.heartbeat_encode(6, 8, 0, 0, 0).pack(gcs)
                            os.write(master, packet + packet)
                            seq += 1
                            if silent_after_first:
                                return
                        # Statistik RF dan heartbeat Pixhawk tetap masuk saat GCS berhenti.
                        raw_radio = radio.radio_status_encode(255 if 0.7 < elapsed < 0.85 else 139,
                                                              167, 94, 76, 50, 0, 0).pack(radio)
                        raw_local = local.heartbeat_encode(2, 3, 0, 0, 0).pack(local)
                        os.write(master, raw_radio + raw_local)
                        done.wait(0.05)

                thread = threading.Thread(target=send)
                thread.start()
                stdout, stderr = process.communicate(timeout=7)
                done.set()
                thread.join(timeout=2)
                self.assertEqual(process.returncode, 0, stdout + stderr)
                summary = json.loads((directory / "summary.json").read_text())
                events = read_events(directory / "heartbeat_events.jsonl")
                hb = summary["heartbeat"]
                self.assertIsNone(summary["error"])
                self.assertEqual(hb["loss_episodes"], 1)
                lost = next(e for e in events if e["event"] == "HEARTBEAT_LOST")
                self.assertGreaterEqual(lost["observed_delay_s"], 0)
                if silent_after_first:
                    self.assertEqual(summary["samples"], 0)
                    self.assertEqual(hb["status"], "LOST")
                    self.assertEqual(hb["recoveries"], 0)
                else:
                    self.assertEqual(hb["status"], "CONNECTED")
                    self.assertEqual(hb["recoveries"], 1)
                    self.assertGreater(hb["ignored_messages"], 0)
                    self.assertGreater(hb["duplicate_messages"], 0)
                    self.assertGreater(summary["invalid_radio"], 0)
                    self.assertIn("HEARTBEAT_RECOVERED", stdout)
                # Tidak mengotori events.jsonl operator dengan event heartbeat otomatis.
                self.assertEqual((directory / "events.jsonl").read_text(), "")
                self.assertTrue((directory / "heartbeat.csv").stat().st_size > 0)
                metadata = json.loads(paths[0].read_text())
                self.assertEqual(metadata["recording_version"], 2)
                os.set_blocking(master, False)
                with self.assertRaises(BlockingIOError):
                    os.read(master, 1024)
            finally:
                done.set()
                if thread is not None:
                    thread.join(timeout=2)
                if process is not None and process.poll() is None:
                    process.kill()
                    process.communicate()
                os.close(master)
                os.close(slave)

    def test_timeout_and_recovery_while_rf_and_local_heartbeat_continue(self):
        self.run_virtual_recording()

    def test_timeout_works_during_complete_serial_silence(self):
        self.run_virtual_recording(silent_after_first=True)


if __name__ == "__main__":
    unittest.main()
