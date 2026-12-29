import csv
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

FT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FT))

import als_live  # noqa: E402
import lora_sx127x as lx  # noqa: E402
from replay import load_recording  # noqa: E402
from src.evaluator import AlsEvaluator, PARAMETERS  # noqa: E402

PARAMS = FT / "parameter_als_v2.json"
DATA = FT / "data"


def live_trigger(session, name):
    kwargs, _ = als_live.load_locked_config(PARAMS, name, "sik433-v2")
    live = als_live.LiveAls(AlsEvaluator(**kwargs))
    for elapsed, _, kind, payload in load_recording(DATA / session)["timeline"]:
        if kind == "heartbeat":
            live.on_heartbeat(payload)
        elif kind == "mark" and payload["phase"] == "move":
            live.on_move(elapsed)
        elif kind == "radio":
            values = payload["values"]
            live.on_sample(elapsed, {p: values[p] for p in PARAMETERS} if values else None)
    return live.trigger


class LockedConfigTest(unittest.TestCase):
    def test_c_and_uses_locked_values_and_floor_hash(self):
        kwargs, manifest = als_live.load_locked_config(PARAMS, "C-AND", "sik433-v2")
        self.assertEqual((kwargs["mode"], kwargs["combination"]), ("C", "AND"))
        self.assertEqual((kwargs["alpha"], kwargs["beta"], kwargs["u"]), (0.125, 0.1, 4.0))
        self.assertEqual(kwargs["floors"], {"rssi": 77.8, "remrssi": 73.4,
                                            "snr_local": 19.8, "snr_remote": 30.0})
        self.assertEqual(manifest["hard_floor"]["version"], "HF-OPS-002")

    def test_wrong_config_id_or_changed_floor_refused(self):
        with self.assertRaises(ValueError):
            als_live.load_locked_config(PARAMS, "C-AND", "sik433-v1")
        with patch("als_live.sha256", return_value="0" * 64):
            with self.assertRaises(ValueError):
                als_live.load_locked_config(PARAMS, "C-AND", "sik433-v2")


@unittest.skipUnless((DATA / "20261117_210914_304614").exists(), "rekaman validasi tidak tersedia")
class ReplayEquivalenceTest(unittest.TestCase):
    """Trigger live harus identik dengan replay validasi/pengembangan (PARAM-OPS-001)."""

    def test_validation_sessions_all_configs(self):
        path = FT / "results/validation_v2_final/per_config_session.csv"
        with path.open() as stream:
            rows = list(csv.DictReader(stream))
        for row in rows:
            with self.subTest(session=row["session"], config=row["config"]):
                trig = live_trigger(row["session"], row["config"])
                if not row["trigger_s"]:
                    self.assertIsNone(trig)
                else:
                    self.assertAlmostEqual(trig["logical_elapsed_s"], float(row["trigger_s"]), places=2)
                    self.assertEqual(trig["retro"], row["category"] == "FP_NORMAL")

    def test_development_sessions_all_configs(self):
        configs = json.loads(PARAMS.read_text())["configurations"]
        for name, cfg in configs.items():
            for r in cfg["dev_results"]:
                with self.subTest(session=r["session"], config=name):
                    trig = live_trigger(r["session"], name)
                    if r["trigger_s"] is None:
                        self.assertIsNone(trig)
                    else:
                        self.assertAlmostEqual(trig["logical_elapsed_s"], r["trigger_s"], places=2)


class FakeEval:
    """Evaluasi palsu: switch bila nilai rssi < 0."""

    def __init__(self):
        self.latched = False

    def evaluate(self, values, armed=True):
        valid = bool(values)
        switch = valid and values["rssi"] < 0

        class D:
            pass
        d = D()
        d.switch = switch
        first = bool(armed and switch and not self.latched)
        self.latched |= first

        class R:
            pass
        r = R()
        r.valid, r.ready, r.decision, r.first_trigger = valid, True, d, first
        return r


def v(x):
    return {"rssi": x, "remrssi": 0, "snr_local": 0, "snr_remote": 0}


class LiveAlsTest(unittest.TestCase):
    def test_bad_before_base_is_warmup_and_after_base_is_retro_fp(self):
        live = als_live.LiveAls(FakeEval())
        live.on_heartbeat({"event": "HEARTBEAT_CONNECTED", "elapsed_s": 1.0})
        for t, x in [(0.5, -1), (1.0, 1), (2.0, -1), (3.0, 1), (4.0, -1), (5.0, 1)]:
            self.assertIsNone(live.on_sample(t, v(x))[1])  # tidak armed sebelum move
        trig = live.on_move(6.0)  # N=5 (1..5), base = sampel ke-2 = 3.0 -> BAD 4.0
        self.assertEqual(live.warmup_n, 5)
        self.assertEqual(live.base, 3.0)
        self.assertEqual(trig, {"logical_elapsed_s": 4.0, "retro": True})
        self.assertIsNone(live.on_sample(7.0, v(-1))[1])  # sudah latch

    def test_trigger_after_move_and_invalid_sample_ignored(self):
        live = als_live.LiveAls(FakeEval())
        live.on_heartbeat({"event": "HEARTBEAT_CONNECTED", "elapsed_s": 0.0})
        live.on_sample(1.0, v(1))
        self.assertIsNone(live.on_move(2.0))
        self.assertIsNone(live.on_sample(3.0, None)[1])
        self.assertEqual(live.on_sample(4.0, v(-1))[1], {"logical_elapsed_s": 4.0, "retro": False})
        self.assertIsNone(live.on_move(9.0))  # move kedua diabaikan


class Clock:
    def __init__(self):
        self.t0 = time.monotonic()

    def __call__(self):
        return time.monotonic() - self.t0


class LoRaBeaconTest(unittest.TestCase):
    def make(self, mode, interval=0.05):
        rows, sent = [], threading.Event()

        def send(payload):
            t = time.monotonic()
            return {"tx_done": True, "t_start": t, "t_done": t + 0.001, "dio0_at_txdone": 1}

        def on_sent(row):
            rows.append(row)
            sent.set()
        b = als_live.LoRaBeacon(send, mode, 7, interval, Clock(), on_sent)
        return b, rows

    def test_trigger_mode_silent_until_trigger_then_periodic(self):
        b, rows = self.make("trigger")
        b.set_sik([80, 75, 40, 45])
        b.start()
        time.sleep(0.15)
        self.assertEqual(rows, [])
        b.trigger({"logical_elapsed_s": 12.5, "retro": False, "decision_elapsed_s": 12.6})
        time.sleep(0.2)
        b.stop()
        self.assertGreaterEqual(len(rows), 3)
        first = rows[0]
        self.assertEqual(first["flags"], lx.FLAG_ALS_TRIGGER)
        self.assertEqual(first["trigger_logical_elapsed_s"], 12.5)
        self.assertEqual(first["trigger_decision_elapsed_s"], 12.6)
        self.assertEqual(rows[1]["trigger_logical_elapsed_s"], "")
        pkt = lx.decode_packet(bytes.fromhex(first["payload_hex"]))
        self.assertEqual((pkt["trial"], pkt["seq"], pkt["sik_rssi"], pkt["sik_remnoise"]), (7, 0, 80, 45))
        self.assertEqual([r["seq"] for r in rows], list(range(len(rows))))
        self.assertIsNone(b.error)

    def test_beacon_mode_flags_change_after_retro_trigger(self):
        b, rows = self.make("beacon")
        b.start()
        time.sleep(0.12)
        n_before = len(rows)
        b.trigger({"logical_elapsed_s": 1.0, "retro": True})
        time.sleep(0.12)
        b.stop()
        self.assertGreaterEqual(n_before, 2)
        self.assertTrue(all(r["flags"] == lx.FLAG_BEACON for r in rows[:n_before]))
        after = rows[n_before]
        self.assertEqual(after["flags"], lx.FLAG_BEACON | lx.FLAG_ALS_TRIGGER | als_live.FLAG_RETRO)
        self.assertEqual(after["sik_rssi"], lx.SIK_INVALID)  # belum ada RF -> 255

    def test_send_exception_recorded_not_raised(self):
        b = als_live.LoRaBeacon(lambda p: 1 / 0, "beacon", 1, 0.05, Clock(), lambda r: None)
        b.start()
        b.thread.join(1)
        self.assertIn("ZeroDivisionError", b.error)


    def test_calibrate_after_stop_continues_seq_with_cal_flag(self):
        b, rows = self.make("trigger", interval=0.02)
        b.start()
        b.trigger({"logical_elapsed_s": 3.0, "retro": False, "decision_elapsed_s": 3.0})
        time.sleep(0.08)
        b.stop()
        n_test = len(rows)
        self.assertEqual(b.calibrate(5, interval=0.01), 5)
        cal = rows[n_test:]
        self.assertEqual([r["seq"] for r in cal], list(range(n_test, n_test + 5)))
        self.assertTrue(all(r["flags"] == lx.FLAG_CAL for r in cal))
        self.assertTrue(all(r["trigger_logical_elapsed_s"] == "" for r in cal))
        self.assertEqual(lx.decode_packet(bytes.fromhex(cal[0]["payload_hex"]))["flags"], lx.FLAG_CAL)
        self.assertEqual(b.sent, n_test + 5)

    def make_recovering(self, results, recover):
        rows, log, it = [], [], iter(results)

        def send(payload):
            if next(it):
                return {"tx_done": True, "t_start": 0.0, "t_done": 0.66, "dio0_at_txdone": 1}
            return {"tx_done": False, "t_start": None, "t_done": None,
                    "dio0_at_txdone": None, "fault": "radio_reset"}
        return als_live.LoRaBeacon(send, "trigger", 7, 1.0, Clock(), rows.append,
                                   recover=recover, on_recovery=log.append), rows, log

    def test_failed_tx_recovers_and_resends_same_seq(self):
        calls = []
        b, rows, log = self.make_recovering([False, True, True], lambda: calls.append(1))
        b._send_one(lx.FLAG_ALS_TRIGGER, (1, 2, 3, 4))
        b._send_one(lx.FLAG_ALS_TRIGGER, (1, 2, 3, 4))
        self.assertEqual(len(calls), 1)
        self.assertEqual([(r["seq"], r["tx_done"], r["tx_attempts"]) for r in rows],
                         [(0, 1, 2), (1, 1, 1)])
        self.assertEqual((log[0]["seq"], log[0]["fault"], log[0]["ok"]), (0, "radio_reset", True))
        self.assertEqual(lx.decode_packet(bytes.fromhex(rows[0]["payload_hex"]))["t_ms"], rows[0]["t_ms"])

    def test_failed_recovery_logged_and_beacon_continues(self):
        def recover():
            raise OSError("RegVersion 0x00")
        b, rows, log = self.make_recovering([False, True], recover)
        b._send_one(0, (1, 2, 3, 4))
        b._send_one(0, (1, 2, 3, 4))
        self.assertEqual([r["tx_done"] for r in rows], [0, 1])
        self.assertFalse(log[0]["ok"])
        self.assertIn("0x00", log[0]["error"])

    def test_retry_is_bounded(self):
        b, rows, log = self.make_recovering([False, False], lambda: None)
        b._send_one(0, (1, 2, 3, 4))
        self.assertEqual((rows[0]["tx_done"], rows[0]["tx_attempts"], len(log)), (0, 2, 1))

    def test_calibrate_refuses_while_running(self):
        b, _ = self.make("trigger")
        b.start()
        try:
            with self.assertRaises(RuntimeError):
                b.calibrate(1)
        finally:
            b.stop()


class AlsLiveFilesTest(unittest.TestCase):
    def test_marks_tail_partial_line_arms_once_and_logs(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            kwargs, manifest = als_live.load_locked_config(PARAMS, "C-AND", "sik433-v2")
            als = als_live.AlsLive(d, kwargs, manifest, Clock())
            ev = d / "events.jsonl"
            with ev.open("w") as f:
                f.write(json.dumps({"elapsed_s": 1.0, "phase": "hold", "distance_m": 0}) + "\n")
                f.write('{"elapsed_s": 5.0, "phase": "mo')  # baris belum lengkap
            als.poll_marks()
            self.assertIsNone(als.live.move_at)
            with ev.open("a") as f:
                f.write('ve", "distance_m": 0}\n')
                f.write(json.dumps({"elapsed_s": 9.0, "phase": "move", "distance_m": 200}) + "\n")
            als.poll_marks()
            self.assertEqual(als.live.move_at, 5.0)
            als.close()
            with (d / "als_live.jsonl").open() as stream:
                events = [json.loads(line)["event"] for line in stream]
            self.assertEqual(events, ["START", "ARMED", "STOP"])


    def test_close_sends_calibration_without_trigger_and_logs(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            kwargs, manifest = als_live.load_locked_config(PARAMS, "C-AND", "sik433-v2")

            def send(payload):
                t = time.monotonic()
                return {"tx_done": True, "t_start": t, "t_done": t + 0.001, "dio0_at_txdone": 1}
            holder = {}
            beacon = als_live.LoRaBeacon(send, "trigger", 201, 0.01, Clock(),
                                         lambda row: holder["als"].on_tx(row))
            als = als_live.AlsLive(d, kwargs, manifest, Clock(), beacon, cal_count=4)
            holder["als"] = als
            beacon.start()
            time.sleep(0.05)  # ALS tidak memicu -> tidak ada paket uji
            als.close()
            with (d / "lora_tx.csv").open(newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual([(r["seq"], r["flags"]) for r in rows], [(str(i), str(lx.FLAG_CAL)) for i in range(4)])
            events = [json.loads(line) for line in (d / "als_live.jsonl").read_text().splitlines()]
            self.assertEqual([e["event"] for e in events], ["START", "LORA_CAL_START", "LORA_CAL_END", "STOP"])
            self.assertEqual(events[-1]["lora_cal_sent"], 4)


class CliTest(unittest.TestCase):
    def test_lora_requires_confirm_and_trial(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("field_cli_live", FT / "field_test.py")
        field_test = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(field_test)
        with patch("record.run", return_value=0), self.assertRaises(SystemExit):
            field_test.main(["record", "--lora", "trigger", "--lora-trial", "1"])
        with patch("record.run", return_value=0), self.assertRaises(SystemExit):
            field_test.main(["record", "--lora", "beacon", "--confirm-tx"])
        with patch("record.run", return_value=0), self.assertRaises(SystemExit):
            field_test.main(["record", "--lora", "beacon", "--confirm-tx", "--lora-trial", "1",
                             "--lora-interval", "0.5"])
        with patch("record.run", return_value=0) as rec:
            self.assertEqual(field_test.main(["record", "--lora", "trigger", "--confirm-tx",
                                              "--lora-trial", "3"]), 0)
            args = rec.call_args[0][0]
            self.assertEqual((args.lora, args.lora_trial, args.lora_interval), ("trigger", 3, 1.0))
            self.assertIsNone(args.lora_cal)  # record.run memakai bawaan 20 (trigger) / 0 (beacon)
        with patch("record.run", return_value=0), self.assertRaises(SystemExit):
            field_test.main(["record", "--lora", "trigger", "--confirm-tx", "--lora-trial", "3",
                             "--lora-cal", "-1"])


class SessionWriterListenerTest(unittest.TestCase):
    def test_writer_forwards_heartbeat_and_radio_to_listener(self):
        from contextlib import ExitStack
        from pymavlink.dialects.v20 import ardupilotmega as mav
        from record import PassiveParser, SessionWriter

        class Listener:
            def __init__(self):
                self.hb, self.radio = [], []

            def on_heartbeat(self, event):
                self.hb.append(event["event"])

            def on_radio(self, elapsed, values, raw):
                self.radio.append((elapsed, None if values is None else values["snr_local"], raw["rssi"]))

        listener = Listener()
        gcs = mav.MAVLink(None, srcSystem=255, srcComponent=190)
        uav = mav.MAVLink(None, srcSystem=51, srcComponent=68)
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
            writer = SessionWriter(Path(temp), stack, "RADIO_STATUS", (51, 68), listener=listener)
            frames = [(gcs.heartbeat_encode(6, 8, 0, 0, 0).pack(gcs), 1.0),
                      (uav.radio_status_encode(139, 167, 94, 76, 50, 0, 0).pack(uav), 1.5),
                      (uav.radio_status_encode(255, 167, 94, 76, 50, 0, 0).pack(uav), 2.0)]
            for raw, t in frames:
                for msg in PassiveParser().feed(raw):
                    writer.accept(msg, 100 + t, t)
        self.assertEqual(listener.hb, ["HEARTBEAT_CONNECTED"])
        self.assertEqual(listener.radio, [(1.5, 139 - 76, 139), (2.0, None, 255)])  # urutan: rssi, remrssi, txbuf, noise


class UjiShortcutTest(unittest.TestCase):
    def cli(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("field_cli_uji", FT / "field_test.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_uji1_uji2_map_to_record_with_auto_trial(self):
        cli = self.cli()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name, trial in (("a", 101), ("b", 102), ("c", 201), ("d", None)):
                (root / name).mkdir()
                lora = None if trial is None else {"trial": trial}
                (root / name / "metadata.json").write_text(json.dumps({"lora": lora}))
            self.assertEqual(cli.next_lora_trial(root, 100), 103)
            self.assertEqual(cli.next_lora_trial(root, 200), 202)
            with patch.object(cli, "saved_outdir", return_value=root), \
                    patch("record.run", return_value=0) as rec:
                self.assertEqual(cli.main(["uji1"]), 0)
                a = rec.call_args[0][0]
                self.assertEqual((a.lora, a.lora_trial, a.confirm_tx, a.config_id), ("beacon", 103, True, "sik433-v2"))
                cli.main(["uji2", "--lora-trial", "250"])
                a = rec.call_args[0][0]
                self.assertEqual((a.lora, a.lora_trial), ("trigger", 250))



class TriggerCauseTest(unittest.TestCase):
    FLOORS = {"rssi": 77.8, "remrssi": 73.4, "snr_local": 19.8, "snr_remote": 30.0}

    def run_live(self, samples, move_at):
        ev = AlsEvaluator(alpha=0.125, beta=0.10, u=4.0, mode="C", combination="AND", floors=self.FLOORS)
        live = als_live.LiveAls(ev)
        live.on_heartbeat({"event": "HEARTBEAT_CONNECTED", "elapsed_s": 0.0})
        retro = None
        for t, vals in samples:
            if t >= move_at and live.move_at is None:
                retro = live.on_move(move_at)
            live.on_sample(t, dict(zip(PARAMETERS, vals)))
        if live.move_at is None:
            retro = live.on_move(move_at)
        return live, retro

    def stable(self, n, start=0.0):
        return [(start + i, (180 + i % 2, 170 + i % 2, 120 + i % 2, 140 + i % 2)) for i in range(n)]

    def test_sudden_drop_above_floor_is_ewma(self):
        live, _ = self.run_live(self.stable(20) + [(20.0, (150, 140, 90, 110))], move_at=10.0)
        self.assertEqual(live.trigger["logical_elapsed_s"], 20.0)
        c = live.trigger_cause
        self.assertEqual(c["penyebab"], "EWMA")
        self.assertTrue(c["ewma_saja_cukup"])
        self.assertFalse(c["hf_saja_cukup"])
        self.assertTrue(all(i["bad_oleh"] == "EWMA" for i in c["indikator"].values()))
        self.assertEqual(c["indikator"]["rssi"]["floor"], 77.8)

    def test_gradual_drop_below_floor_is_hard_floor(self):
        ramp = [(10.0 + i, (180 - 4 * i, 170 - 4 * i, 120 - 4 * i, 140 - 4 * i)) for i in range(1, 40)]
        live, _ = self.run_live(self.stable(10) + ramp, move_at=5.0)
        self.assertIsNotNone(live.trigger)
        self.assertEqual(live.trigger_cause["penyebab"], "HARD_FLOOR")
        self.assertIn("HARD_FLOOR", live.status())

    def test_retro_trigger_keeps_cause_from_near_block(self):
        live, retro = self.run_live(self.stable(20) + [(20.0, (150, 140, 90, 110)), (21.0, (180, 170, 120, 140))],
                                    move_at=22.0)
        self.assertEqual(retro, {"logical_elapsed_s": 20.0, "retro": True})
        self.assertEqual(live.trigger_cause["penyebab"], "EWMA")

    def test_fake_result_without_details_gives_none(self):
        live = als_live.LiveAls(FakeEval())
        live.on_heartbeat({"event": "HEARTBEAT_CONNECTED", "elapsed_s": 0.0})
        live.on_move(1.0)
        live.on_sample(2.0, v(-1))
        self.assertIsNone(live.trigger_cause)
        self.assertEqual(als_live.format_cause(None), "penyebab: tidak tersedia")


FLOORS = {"rssi": 77.8, "remrssi": 73.4, "snr_local": 19.8, "snr_remote": 30.0}


def q(r, rr, s, sr):
    return {"rssi": r, "remrssi": rr, "snr_local": s, "snr_remote": sr}


class TriggerCauseTest(unittest.TestCase):
    def run_live(self, seq, move_at=None):
        live = als_live.LiveAls(AlsEvaluator(0.125, 0.10, 4.0, "C", "AND", FLOORS))
        live.on_heartbeat({"event": "HEARTBEAT_CONNECTED", "elapsed_s": 0.0})
        trig = None
        for i, x in enumerate(seq, 1):
            if move_at is not None and i == move_at:
                trig = live.on_move(i - 0.5) or trig
            trig = live.on_sample(float(i), x)[1] or trig
        return live, trig

    def test_ewma_only_step_drop_above_floor(self):
        seq = [q(180, 170, 120, 140)] * 20 + [q(150, 140, 90, 110)]
        live, trig = self.run_live(seq, move_at=15)
        self.assertEqual(trig["logical_elapsed_s"], 21.0)
        c = live.trigger_cause
        self.assertEqual(c["penyebab"], "EWMA")
        self.assertTrue(c["ewma_saja_cukup"])
        self.assertFalse(c["hf_saja_cukup"])
        self.assertEqual(c["indikator"]["rssi"]["bad_oleh"], "EWMA")
        self.assertEqual(c["indikator"]["rssi"]["floor"], 77.8)

    def test_hard_floor_only_after_gradual_decline(self):
        # turun 1/sampel dengan derau +-15: deviasi EWMA besar sehingga hanya HF yang memicu
        seq = [q(*(b - i + (15 if i % 2 else -15) for b in (130, 125, 70, 80))) for i in range(90)]
        live, trig = self.run_live(seq, move_at=5)
        self.assertIsNotNone(trig)
        c = live.trigger_cause
        self.assertEqual(c["penyebab"], "HARD_FLOOR")
        self.assertTrue(all(i["bad_oleh"] in ("HF", "EWMA+HF") for i in c["indikator"].values()))
        self.assertIn("HARD_FLOOR", als_live.format_cause(c))

    def test_retro_trigger_keeps_cause_from_warmup_block(self):
        seq = [q(180, 170, 120, 140)] * 20 + [q(150, 140, 90, 110)] + [q(180, 170, 120, 140)] * 3
        live, trig = self.run_live(seq, move_at=24)
        self.assertTrue(trig["retro"])
        self.assertEqual(live.trigger_cause["penyebab"], "EWMA")

    def test_fake_evaluator_without_details_gives_none(self):
        self.assertIsNone(als_live.trigger_cause(object(), "AND"))
        self.assertIn("tidak tersedia", als_live.format_cause(None))


if __name__ == "__main__":
    unittest.main()
