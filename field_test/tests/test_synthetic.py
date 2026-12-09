"""Integration checks for provenance, raw consistency, injected timing and latch."""

import csv
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import PARAMETERS, write_json
from replay import load_recording
from synthetic import (build_base, configurations, evaluate_scenario, make_scenario, output_path,
                       ramp_floor_plan)


class SyntheticTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / "source"
        self.directory.mkdir()
        units = {p: "raw" if p in ("rssi", "remrssi") else "raw_difference" for p in PARAMETERS}
        write_json(self.directory / "metadata.json", {"schema_version": 1, "units": units})
        write_json(self.directory / "summary.json", {"elapsed_s": 10})
        (self.directory / "events.jsonl").write_text(
            '{"elapsed_s":0,"distance_m":0,"phase":"hold","state":"unknown"}\n'
            '{"elapsed_s":9,"distance_m":0,"phase":"move","state":"unknown"}\n')
        with (self.directory / "samples.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["elapsed_s", "sysid", "compid", "message_type", "rssi", "remrssi", "noise", "remnoise"])
            writer.writeheader()
            for t in range(10):
                writer.writerow(dict(elapsed_s=t, sysid=51, compid=68, message_type="RADIO_STATUS",
                                     rssi=100, remrssi=100, noise=20, remnoise=20))
        self.recording = load_recording(self.directory)
        self.floors = dict.fromkeys(PARAMETERS, 90)
        self.base, self.meta = build_base(self.recording, self.floors, baseline_samples=20)

    def test_generation_is_deterministic_and_does_not_edit_source(self):
        before = (self.directory / "samples.csv").read_bytes()
        second, meta = build_base(self.recording, self.floors, baseline_samples=20)
        self.assertEqual(second, self.base)
        self.assertEqual(meta, self.meta)
        self.assertEqual(before, (self.directory / "samples.csv").read_bytes())
        self.assertTrue(all(row[p] >= self.floors[p] + 10 for row in second for p in PARAMETERS))
        self.assertFalse(meta["independent_field_validation"])

    def test_source_pattern_stops_before_hb_outage_not_after_timeout(self):
        self.recording["timeline"].append((9, 0, "heartbeat", {
            "event": "HEARTBEAT_LOST", "elapsed_s": 9,
            "effective_elapsed_s": 9, "last_heartbeat_elapsed_s": 4}))
        rows, meta = build_base(self.recording, self.floors, baseline_samples=20)
        self.assertEqual(meta["source_block_stop_s"], 4)
        self.assertEqual(meta["source_block_valid_RF"], 4)
        self.assertTrue(all(r["source_elapsed_s"] < 4 for r in rows))

    def test_local_spike_changes_two_indicators_not_four(self):
        rows, meta = make_scenario(self.base, "spike_down_local", 20)
        self.assertEqual(rows[20]["rssi"], self.base[20]["rssi"] - 40)
        self.assertEqual(rows[20]["snr_local"], rows[20]["rssi"] - rows[20]["noise"])
        self.assertEqual(rows[20]["snr_remote"], self.base[20]["snr_remote"])
        configs = [c for c in configurations(self.floors, True) if c["mode"] == "B"]
        result = evaluate_scenario(rows, meta, configs, 10, 20)
        self.assertEqual([r["first_trigger_s"] for r in result], [20, None, None])

    def test_gap_removes_measurements_without_retiming_or_filling(self):
        rows, meta = make_scenario(self.base, "RF_gap_10s", 20)
        self.assertEqual(meta["injection_t0_s"], 20)
        self.assertEqual([r["elapsed_s"] for r in rows[19:22]], [19, 30, 31])
        self.assertEqual(len(meta["removed_sample_indices"]), 10)

    def test_invalid_and_remote_zero_have_different_validity(self):
        rows, _ = make_scenario(self.base, "invalid_255_3", 20)
        self.assertTrue(all(not r["valid_radio"] and r["snr_local"] is None for r in rows[20:23]))
        zero, _ = make_scenario(self.base, "remote_zero_5", 20)
        self.assertTrue(all(r["valid_radio"] and r["snr_remote"] == 0 for r in zero[20:25]))

    def test_drop_recovery_drop_keeps_single_first_activation(self):
        rows, meta = make_scenario(self.base, "drop_recovery_drop", 20)
        configs = [c for c in configurations(self.floors, True) if c["mode"] == "B"]
        for r in evaluate_scenario(rows, meta, configs, 10, 20):
            self.assertEqual(r["trigger_count"], 1)
            self.assertEqual(r["first_trigger_s"], 20)
            self.assertTrue(r["final_latched"])

    def test_warmup_spike_is_not_a_trigger(self):
        rows, meta = make_scenario(self.base, "spike_during_warmup", 20)
        configs = [c for c in configurations(self.floors, True) if c["mode"] == "B"]
        for r in evaluate_scenario(rows, meta, configs, 10, 20):
            self.assertEqual(r["warmup_trigger_count"], 0)
            self.assertIsNone(r["first_trigger_s"])

    def test_ramp_to_floor_crosses_all_floors_at_field_rate(self):
        for name, rate in (("ramp_to_floor_slow", 0.3), ("ramp_to_floor_fast", 1.2)):
            plan = ramp_floor_plan(self.base, self.floors, 20, rate)
            base, _ = build_base(self.recording, self.floors, baseline_samples=20,
                                 tail_samples=plan["tail_samples"])
            rows, meta = make_scenario(base, name, 20, self.floors)
            self.assertEqual(meta["ramp_rate_raw_per_sample"], rate)
            # Linear decline of RSSI/REMRSSI at the stated rate; noise untouched.
            self.assertEqual(rows[20]["rssi"], base[20]["rssi"] - round(rate))
            self.assertEqual(rows[29]["rssi"], base[29]["rssi"] - round(rate * 10))
            self.assertEqual(rows[25]["noise"], base[25]["noise"])
            # After the ramp every indicator is below its floor during the hold.
            hold = rows[20 + meta["ramp_samples"]:20 + meta["ramp_samples"] + meta["hold_samples"]]
            self.assertTrue(hold)
            self.assertTrue(all(r[p] < self.floors[p] for r in hold for p in PARAMETERS))
            self.assertEqual(len(rows), 20 + plan["tail_samples"])  # no recovery appended
            # Before the reference crossing no indicator is nominally at/below floor.
            k = meta["floor_crossing_reference_index"]
            self.assertTrue(all(r[p] > self.floors[p] for r in rows[:20] for p in PARAMETERS))
            self.assertEqual(meta["floor_crossing_reference_s"], rows[k]["elapsed_s"])
            self.assertTrue(all(rows[k][p] <= self.floors[p] for p in PARAMETERS))
            configs = [c for c in configurations(self.floors, True) if c["mode"] == "B"]
            result = {r["combination"]: r for r in evaluate_scenario(rows, meta, configs, 10, 20)}
            self.assertEqual(result["AND"]["first_trigger_s"], meta["floor_crossing_reference_s"])
            self.assertEqual(result["AND"]["response_vs_floor_reference_s"], 0)
            self.assertLessEqual(result["OR"]["first_trigger_s"], result["AND"]["first_trigger_s"])

    def test_ramp_to_floor_requires_floors_and_long_tail(self):
        with self.assertRaises(ValueError):
            make_scenario(self.base, "ramp_to_floor_slow", 20)
        with self.assertRaises(ValueError):
            make_scenario(self.base, "ramp_to_floor_slow", 20, self.floors)  # tail 120 too short

    def test_ofat_deduplicates_floor_control_and_protects_paths(self):
        configs = configurations(self.floors)
        self.assertEqual(len(configs), 57)
        self.assertEqual(sum(c["mode"] == "B" for c in configs), 3)
        for path in (self.directory, self.directory / "derived", self.directory.parent,
                     ROOT / "data" / "synthetic_test"):
            with self.assertRaises(ValueError):
                output_path(path, [self.directory])
        with self.assertRaises(ValueError):
            build_base(self.recording, self.floors, baseline_samples=21)


if __name__ == "__main__":
    unittest.main()
