import csv
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lora_rx_logger as lg  # noqa: E402
import lora_sx127x as lx  # noqa: E402
import lora_sync as ls  # noqa: E402


def uno_rx_line(pkt, millis, rssi=-50, snr=9.5, ferr=-40):
    """Tiru baris RX lora_rx_gnd.ino v2 untuk paket OK."""
    d = lx.decode_packet(pkt)
    vals = [millis, len(pkt), "OK", d["trial"], d["seq"], "", d["t_ms"], d["flags"],
            d["sik_rssi"], d["sik_remrssi"], d["sik_noise"], d["sik_remnoise"],
            rssi, snr, ferr, pkt.hex().upper()]
    return "RX," + ",".join(str(v) for v in vals)


def synth_session(offset=1_763_700_000.0, drift_ppm=40.0, n=120, interval=1.0,
                  trial=201, t0=300.0, drop=(), jitter_ms=4.0, outlier_seq=None, seed=1):
    """Paket Pi mulai t0 (elapsed sesi) dan baris logger dengan jam laptop yang diketahui."""
    rng = random.Random(seed)
    lines, tx_rows = [("BOOT,lora_rx_gnd_v2", offset - 5, -5.0)], []
    for seq in range(n):
        t = t0 + seq * interval
        pkt = lx.encode_packet(trial, seq, int(t * 1000), lx.FLAG_ALS_TRIGGER, (90, 88, 40, 42))
        tx_rows.append({"trial": trial, "seq": seq, "t_ms": int(t * 1000), "payload_hex": pkt.hex()})
        if seq in drop:
            continue
        t_tx = int(t * 1000) / 1000
        h = t_tx + ls.TOA_S + offset + drift_ppm * 1e-6 * t_tx + rng.uniform(0, jitter_ms) / 1000
        if seq == outlier_seq:
            h += 0.4  # mis. laptop sibuk / buffer USB
        lines.append((uno_rx_line(pkt, 1000 + seq * 1000), h, h - offset))
    lines.append(("STAT,5000,1,0,0,-115,-40", lines[-1][1] + 1, lines[-1][2] + 1))
    return lines, tx_rows


def write_rx_csv(path, lines):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=lg.FIELDS)
        w.writeheader()
        for raw, wall, mono in lines:
            w.writerow(lg.make_row(raw, wall, mono))


def write_tx_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["trial", "seq", "t_ms", "payload_hex"])
        w.writeheader()
        w.writerows(rows)


class LoggerTests(unittest.TestCase):
    def test_run_writes_raw_lines_with_host_time_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "rx.csv"
            counts = lg.run([b"BOOT,lora_rx_gnd_v2\r\n", b"#RX,millis\r\n", b"\r\n",
                             b"RX,1,17,OK\r\n", b"RXERR,5\n", b"sampah\n"], out, echo=None)
            self.assertEqual(counts, {"BOOT": 1, "#": 1, "RX": 1, "RXERR": 1, "OTHER": 1})
            rows = list(csv.DictReader(out.read_text(encoding="utf-8").splitlines()))
            self.assertEqual([r["raw"] for r in rows][2], "RX,1,17,OK")  # baris kosong dilewati
            self.assertTrue(all(float(r["host_wall_epoch"]) > 1e9 for r in rows))
            with self.assertRaises(FileExistsError):
                lg.run([b"BOOT\n"], out, echo=None)

    def test_rx_line_format_matches_parser_columns(self):
        pkt = lx.encode_packet(7, 3, 6000, lx.FLAG_BEACON)
        self.assertEqual(len(uno_rx_line(pkt, 1).split(",")) - 1, len(ls.RX_COLS))


class SyncTests(unittest.TestCase):
    def test_recovers_offset_and_drift_and_maps_both_ways(self):
        lines, tx = synth_session(drift_ppm=40.0, n=1500, outlier_seq=50, drop={10, 11, 70})
        with tempfile.TemporaryDirectory() as d:
            write_rx_csv(Path(d) / "rx.csv", lines)
            write_tx_csv(Path(d) / "tx.csv", tx)
            _, info, trials = ls.analyze(Path(d) / "rx.csv", Path(d) / "tx.csv")
        summ, pkts = trials[201]
        self.assertEqual(summ["outliers"], 1)
        self.assertAlmostEqual(summ["drift_ppm"], 40.0, delta=5.0)
        self.assertEqual(summ["missing_seq"], [10, 11, 70])
        self.assertEqual(summ["payload_mismatch"], [])
        self.assertEqual(summ["n_rx_unique"], 1497)
        self.assertFalse(info["host_clock_step_warning"])
        # residual paket normal hanya jitter (0..4 ms, ditambah pembulatan t_ms)
        normal = [p for p in pkts if p["seq"] != 50]
        self.assertLess(max(abs(p["resid_ms"]) for p in normal), 5.0)
        # waktu terima di jam Pi ≈ t_tx + ToA
        p = normal[0]
        self.assertAlmostEqual(p["t_rx_pi_s"] - p["t_tx_pi_s"], ls.TOA_S, delta=0.005)
        fit = summ
        self.assertAlmostEqual(ls.host_to_pi(ls.pi_to_host(812.3, fit), fit), 812.3, places=6)

    def test_flags_mismatch_corrupt_and_duplicate(self):
        lines, tx = synth_session(n=10)
        tx[4]["payload_hex"] = "00" * 17  # TX log tidak cocok
        lines.insert(3, lines[3])          # baris sama diterima dua kali
        raw = lines[8][0].rsplit(",", 1)  # seq 6
        bad_hex = raw[1][:-2] + ("00" if raw[1][-2:] != "00" else "11")
        lines[8] = (raw[0] + "," + bad_hex, lines[8][1], lines[8][2])  # CRC16 aplikasi rusak
        with tempfile.TemporaryDirectory() as d:
            write_rx_csv(Path(d) / "rx.csv", lines)
            write_tx_csv(Path(d) / "tx.csv", tx)
            packets, _, trials = ls.analyze(Path(d) / "rx.csv", Path(d) / "tx.csv")
        summ, _ = trials[201]
        self.assertEqual(sum(not p["valid"] for p in packets), 1)
        self.assertEqual(summ["n_rx_duplicate"], 1)
        self.assertEqual(summ["payload_mismatch"], [4])

    def test_garbled_rx_line_and_truncated_tx_tail_are_counted_not_fatal(self):
        lines, tx = synth_session(n=10)
        raw = lines[5][0].split(",")
        raw[14] = "-d.0"  # pkt_snr rusak oleh byte serial acak, jumlah kolom tetap
        lines[5] = (",".join(raw), lines[5][1], lines[5][2])
        with tempfile.TemporaryDirectory() as d:
            write_rx_csv(Path(d) / "rx.csv", lines)
            write_tx_csv(Path(d) / "tx.csv", tx)
            with open(Path(d) / "tx.csv", "a", encoding="utf-8") as fh:
                fh.write("1763700999.0,201,1\n" + "\0" * 40)  # ekor terpotong (Pi mati)
            packets, info, trials = ls.analyze(Path(d) / "rx.csv", Path(d) / "tx.csv")
        summ, _ = trials[201]
        self.assertEqual(info["lines"]["RX_MALFORMED"], 1)
        self.assertEqual(summ["n_rx_unique"], 9)
        self.assertEqual(summ["n_tx"], 10)
        self.assertEqual(summ["tx_rows_malformed"], 2)

    def test_host_clock_step_is_flagged(self):
        lines, _ = synth_session(n=20)
        raw, wall, mono = lines[15]
        lines[15:] = [(r, w + 2.0, m) for r, w, m in lines[15:]]  # jam laptop loncat 2 s
        with tempfile.TemporaryDirectory() as d:
            write_rx_csv(Path(d) / "rx.csv", lines)
            _, info, _ = ls.analyze(Path(d) / "rx.csv")
        self.assertTrue(info["host_clock_step_warning"])

    def test_cli_writes_new_output_dir_only(self):
        lines, tx = synth_session(n=15)
        with tempfile.TemporaryDirectory() as d:
            write_rx_csv(Path(d) / "rx.csv", lines)
            out = Path(d) / "hasil"
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                ls.main(["--rx", str(Path(d) / "rx.csv"), "--out-dir", str(out)])
            summ = json.loads((out / "sync_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summ["trials"]["201"]["n_rx_unique"], 15)
            self.assertEqual(len((out / "sync_packets.csv").read_text().splitlines()), 16)
            with self.assertRaises(FileExistsError), contextlib.redirect_stdout(io.StringIO()):
                ls.main(["--rx", str(Path(d) / "rx.csv"), "--out-dir", str(out)])

    def test_toa_matches_profile(self):
        self.assertAlmostEqual(ls.TOA_S, 0.6595, delta=0.001)


if __name__ == "__main__":
    unittest.main()
