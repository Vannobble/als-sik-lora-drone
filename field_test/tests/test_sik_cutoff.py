import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sik_cutoff as sc  # noqa: E402
from pymavlink.dialects.v20 import ardupilotmega as mav2  # noqa: E402

OFFSET = 1_795_000_000.0  # jam laptop = jam Pi + OFFSET (+ drift)
DRIFT_PPM = 30.0


def pi_to_host(t):
    return t + OFFSET + DRIFT_PPM * 1e-6 * t


def write_tlog(path, gaps, end_s, rate_hz=4.0, radio_in_gaps=True):
    """Telemetri UAV (sysid 1) tiap 1/rate kecuali di dalam `gaps` (jam Pi).
    Radio SiK (sysid 51 compid 68, RADIO_STATUS) dan GCS (255) tetap mengirim di dalam gap."""
    uav = mav2.MAVLink(None, srcSystem=1, srcComponent=1)
    radio = mav2.MAVLink(None, srcSystem=51, srcComponent=68)
    gcs = mav2.MAVLink(None, srcSystem=255, srcComponent=190)
    with open(path, "wb") as fh:
        def put(t, msg, m):
            fh.write(struct.pack(">Q", int(pi_to_host(t) * 1e6)) + msg.pack(m))
        n = int(end_s * rate_hz)
        for i in range(n + 1):
            t = i / rate_hz
            if not any(a <= t < b for a, b in gaps):
                if i % 4 == 0:
                    put(t, uav.heartbeat_encode(2, 3, 0, 0, 4), uav)
                else:
                    put(t, uav.attitude_encode(int(t * 1000), 0, 0, 0, 0, 0, 0), uav)
            if i % 4 == 2 and (radio_in_gaps or not any(a <= t < b for a, b in gaps)):
                put(t, radio.radio_status_encode(100, 90, 0, 40, 42, 0, 0), radio)
                put(t, gcs.heartbeat_encode(6, 8, 0, 0, 0), gcs)


def make_session(root, lost, move_s=100.0, end_s=600.0, trial=201):
    """lost: list (t_last_heartbeat, t_recovered atau None) jam Pi."""
    d = Path(root) / "sesi"
    d.mkdir()
    (d / "metadata.json").write_text(json.dumps({"session": "sesi", "lora": {"mode": "trigger", "trial": trial}}))
    (d / "summary.json").write_text(json.dumps({"elapsed_s": end_s}))
    (d / "events.jsonl").write_text(
        json.dumps({"elapsed_s": 20.0, "distance_m": 0, "phase": "hold"}) + "\n"
        + json.dumps({"elapsed_s": move_s, "distance_m": 0, "phase": "move"}) + "\n")
    ev = [{"event": "HEARTBEAT_CONNECTED", "elapsed_s": 0.5}]
    for last, rec in lost:
        ev.append({"event": "HEARTBEAT_LOST", "elapsed_s": last + 5.05, "effective_elapsed_s": last + 5.0})
        if rec is not None:
            ev.append({"event": "HEARTBEAT_RECOVERED", "elapsed_s": rec})
    (d / "heartbeat_events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev))
    return d


def write_sync(root, trial=201, span=(0.0, 620.0)):
    p = Path(root) / "sync_summary.json"
    p.write_text(json.dumps({"trials": {str(trial): {
        "offset_s": OFFSET, "drift_ppm": DRIFT_PPM, "t_tx_span_s": list(span),
        "resid_abs_median_ms": 2.0, "resid_abs_max_ms": 6.0}}}))
    return p


class SikCutoffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_case(self, lost, gaps, **kw):
        sess = make_session(self.root, lost, **{k: v for k, v in kw.items() if k in ("move_s", "end_s")})
        tlog = self.root / "run.tlog"
        write_tlog(tlog, gaps, kw.get("end_s", 600.0))
        return sc.analyze(sess, tlog, write_sync(self.root, span=kw.get("span", (0.0, 620.0))))

    def test_klasifikasi_kedip_lost_saja_dan_putus(self):
        res = self.run_case(
            lost=[(50.0, 75.0),     # sebelum move: putus 20 s tapi bukan "pertama"
                  (200.0, 209.0),   # LOST 4 s, tlog juga kosong -> kedip
                  (300.0, 330.0),   # LOST 25 s, tlog normal -> bukan putus
                  (400.0, 450.0)],  # LOST 45 s + tlog kosong -> putus pertama
            gaps=[(45.0, 80.0), (199.0, 210.0), (398.0, 452.0)])
        reasons = [e["reason"] for e in res["pi_lost_episodes"]]
        self.assertEqual(reasons, ["PUTUS", "KEDIP_<10s", "LOST_TANPA_TLOG_KOSONG", "PUTUS"])
        self.assertEqual(res["uav_sysid"], 1)
        self.assertEqual(res["n_cutoffs"], 2)
        first = res["first_cutoff"]
        # mulai = max(LOST Pi 405, tlog kosong ±398+5) = 405; selesai = min(450, 452)
        self.assertAlmostEqual(first["start_s"], 405.0, places=2)
        self.assertAlmostEqual(first["duration_s"], 45.0, delta=0.3)
        self.assertFalse(first["censored"])
        self.assertFalse(first["extrapolated"])
        self.assertEqual(res["warnings"], [])

    def test_mulai_putus_ikut_tlog_bila_tlog_kosong_lebih_lambat(self):
        res = self.run_case(lost=[(400.0, 450.0)], gaps=[(410.0, 452.0)])
        # tlog: pesan terakhir 409,75 -> kosong mulai 414,75
        self.assertAlmostEqual(res["first_cutoff"]["start_s"], 414.75, delta=0.05)

    def test_radio_status_dan_gcs_tidak_dianggap_telemetri(self):
        res = self.run_case(lost=[(400.0, 450.0)], gaps=[(398.0, 452.0)])
        self.assertIsNotNone(res["first_cutoff"])  # RADIO_STATUS di dalam gap tidak menutup gap

    def test_belum_pulih_sampai_akhir_censored(self):
        res = self.run_case(lost=[(500.0, None)], gaps=[(498.0, 700.0)], end_s=600.0)
        first = res["first_cutoff"]
        self.assertTrue(first["censored"])
        self.assertAlmostEqual(first["duration_s"], 95.0, delta=0.3)
        self.assertTrue(any("belum pulih" in w for w in res["warnings"]))

    def test_tanpa_putus(self):
        res = self.run_case(lost=[(300.0, 330.0)], gaps=[])
        self.assertIsNone(res["first_cutoff"])
        self.assertEqual(res["n_cutoffs"], 0)

    def test_ekstrapolasi_jam_ditandai(self):
        res = self.run_case(lost=[(400.0, 450.0)], gaps=[(398.0, 452.0)], span=(500.0, 620.0))
        self.assertTrue(res["first_cutoff"]["extrapolated"])
        self.assertTrue(any("ekstrapolasi" in w for w in res["warnings"]))

    def test_cli_tidak_menimpa_folder(self):
        sess = make_session(self.root, [(400.0, 450.0)])
        tlog = self.root / "run.tlog"
        write_tlog(tlog, [(398.0, 452.0)], 600.0)
        sync = write_sync(self.root)
        out = self.root / "out"
        args = ["--session", str(sess), "--tlog", str(tlog), "--sync", str(sync), "--out-dir", str(out)]
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sc.main(args), 0)
            self.assertTrue((out / "cutoff_summary.json").exists())
            self.assertTrue((out / "pi_lost_episodes.csv").exists())
            with self.assertRaises(FileExistsError):
                sc.main(args)


if __name__ == "__main__":
    unittest.main()
