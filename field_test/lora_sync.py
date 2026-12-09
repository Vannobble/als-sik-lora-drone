#!/usr/bin/env python3
"""Sinkron jam Pi–laptop lewat paket LoRa dan pencocokan TX/RX (A5, PG-083).

Di lapangan Pi (UAV) dan laptop GCS tidak berbagi jaringan, jadi jam keduanya
disejajarkan memakai paket LoRa itu sendiri:

    t_tx   = t_ms paket / 1000      jam Pi: elapsed sesi recorder (monotonic) atau
                                    elapsed perintah `lora_sx127x.py tx`
    h_rx   = host_wall_epoch        jam laptop saat baris RX diterima logger
    h_rx  ~= t_tx + ToA + a + b*t_tx

ToA = time-on-air teoretis (±659,5 ms untuk 17 byte). a = offset jam, b = drift
(ppm/1e6). Keterlambatan tetap Uno + Serial + USB (ε, beberapa ms) tidak dapat
dipisahkan dari a; asumsinya konstan, jitter-nya tampak sebagai residual. Jarak
tidak berpengaruh (propagasi 300 m ±1 µs), jadi setiap paket yang diterima menjadi
sampel sinkron, di jarak mana pun. Fit per trial karena t_ms mulai dari 0 per run Pi.

Hasil: pemetaan dua arah
    pi_to_host(t)  instan Pi elapsed t -> epoch laptop (untuk tlog Mission Planner)
    host_to_pi(h)  epoch laptop h      -> Pi elapsed
dan per paket t_rx_pi = host_to_pi(h_rx), residual = t_rx_pi - (t_tx + ToA).

Contoh:
    venv/bin/python field_test/lora_sync.py --rx lora_rx_20261124_090000.csv \
        --tx field_test/data/<sesi>/lora_tx.csv --out-dir field_test/results/sync_<sesi>
Folder keluaran harus baru. Berkas masukan tidak diubah.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lora_sx127x as lx  # noqa: E402

TOA_S = lx.airtime_ms(lx.PACKET_LEN, lx.LoRaConfig()) / 1000.0
RX_COLS = ("millis", "len", "status", "trial", "seq", "gap", "t_ms", "flags",
           "sik_rssi", "sik_remrssi", "sik_noise", "sik_remnoise",
           "pkt_rssi", "pkt_snr", "freq_err_hz", "payload_hex")
OUTLIER_MIN_S = 0.020
CLOCK_STEP_WARN_S = 0.050


def read_rx_log(path):
    """Baca CSV logger laptop -> (paket, ringkasan baris)."""
    packets, counts, wall_minus_mono = [], {}, []
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        for row in csv.DictReader(fh):
            kind = row["kind"]
            counts[kind] = counts.get(kind, 0) + 1
            wall, mono = float(row["host_wall_epoch"]), float(row["host_mono_s"])
            wall_minus_mono.append(wall - mono)
            if kind != "RX":
                continue
            parts = row["raw"].split(",")[1:]
            if len(parts) != len(RX_COLS):
                counts["RX_MALFORMED"] = counts.get("RX_MALFORMED", 0) + 1
                continue
            f = dict(zip(RX_COLS, parts))
            try:  # byte serial acak dapat merusak angka walau jumlah kolom tetap
                pkt = {"host_wall_epoch": wall, "host_mono_s": mono, "uno_millis": int(f["millis"]),
                       "uno_status": f["status"], "payload_hex": f["payload_hex"].lower(),
                       "pkt_rssi": float(f["pkt_rssi"]), "pkt_snr": float(f["pkt_snr"]),
                       "freq_err_hz": float(f["freq_err_hz"])}
            except ValueError:
                counts["RX_MALFORMED"] = counts.get("RX_MALFORMED", 0) + 1
                continue
            # Isi paket diperiksa ulang di sini, tidak hanya mengandalkan status Uno.
            try:
                dec = lx.decode_packet(bytes.fromhex(pkt["payload_hex"]))
                pkt.update(dec, valid=True)
            except ValueError as exc:
                pkt.update(valid=False, invalid_reason=str(exc))
            packets.append(pkt)
    step = (max(wall_minus_mono) - min(wall_minus_mono)) if wall_minus_mono else 0.0
    return packets, {"lines": counts, "host_clock_step_s": step,
                     "host_clock_step_warning": step > CLOCK_STEP_WARN_S}


def _ols(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if n < 2 or sxx == 0:
        return my, 0.0
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return my - b * mx, b


def fit_clock(t_tx, h_rx, toa_s=TOA_S, fit_drift=True):
    """Fit h_rx - t_tx - ToA = a + b*t_tx, buang pencilan > max(3*MAD, 20 ms), fit ulang."""
    if not t_tx:
        raise ValueError("tidak ada paket valid untuk sinkron")
    xs = list(t_tx)
    ys = [h - t - toa_s for t, h in zip(t_tx, h_rx)]

    def fit(idx):
        if fit_drift and len(idx) >= 2:
            return _ols([xs[i] for i in idx], [ys[i] for i in idx])
        return statistics.median(ys[i] for i in idx), 0.0

    keep = list(range(len(xs)))
    a, b = fit(keep)
    res = [ys[i] - (a + b * xs[i]) for i in keep]
    med = statistics.median(res)
    mad = statistics.median(abs(r - med) for r in res)
    lim = max(3 * 1.4826 * mad, OUTLIER_MIN_S)
    keep = [i for i, r in zip(keep, res) if abs(r - med) <= lim]
    a, b = fit(keep)
    resid = [ys[i] - (a + b * xs[i]) for i in range(len(xs))]
    used = [abs(resid[i]) for i in keep]
    return {"offset_s": a, "drift_ppm": b * 1e6, "toa_s": toa_s,
            "n": len(xs), "n_used": len(keep), "outliers": len(xs) - len(keep),
            "t_tx_span_s": [min(xs), max(xs)],
            "resid_abs_median_ms": statistics.median(used) * 1000,
            "resid_abs_max_ms": max(used) * 1000,
            "resid_ms": [r * 1000 for r in resid]}


def pi_to_host(t, fit):
    return t + fit["offset_s"] + fit["drift_ppm"] * 1e-6 * t


def host_to_pi(h, fit):
    return (h - fit["offset_s"]) / (1 + fit["drift_ppm"] * 1e-6)


def read_tx_log(path):
    """lora_tx.csv sesi recorder atau logs/lora_tx_*.csv dari `lora_sx127x.py tx`."""
    """Baris terpotong/NUL (mis. Pi mati saat menulis) dilewati dan dihitung di "_malformed"."""
    out, bad = {}, 0
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        for r in csv.DictReader(fh):
            try:
                key = (int(r["trial"]), int(r["seq"]))
            except (TypeError, ValueError):
                bad += 1
                continue
            if r.get("payload_hex") is None:
                bad += 1
                continue
            out[key] = r
    return out, bad


def analyze(rx_path, tx_path=None, fit_drift=True):
    packets, info = read_rx_log(rx_path)
    valid = [p for p in packets if p["valid"]]
    tx, tx_bad = read_tx_log(tx_path) if tx_path else (None, 0)
    trials = {}
    for trial in sorted({p["trial"] for p in valid}):
        # duplikat (trial, seq) = paket sama diterima ulang; pakai yang pertama
        seen, uniq, dup = set(), [], 0
        for p in valid:
            if p["trial"] != trial:
                continue
            if p["seq"] in seen:
                dup += 1
                continue
            seen.add(p["seq"])
            uniq.append(p)
        fit = fit_clock([p["t_ms"] / 1000 for p in uniq], [p["host_wall_epoch"] for p in uniq],
                        fit_drift=fit_drift)
        for p, r in zip(uniq, fit["resid_ms"]):
            p["t_tx_pi_s"] = p["t_ms"] / 1000
            p["t_rx_pi_s"] = host_to_pi(p["host_wall_epoch"], fit)
            p["resid_ms"] = r
        summary = {k: v for k, v in fit.items() if k != "resid_ms"}
        summary.update(n_rx_unique=len(uniq), n_rx_duplicate=dup,
                       seq_range=[min(seen), max(seen)])
        if tx is not None:
            tx_seqs = sorted(s for (t, s) in tx if t == trial)
            mism = [p["seq"] for p in uniq
                    if (trial, p["seq"]) in tx and tx[(trial, p["seq"])]["payload_hex"].lower() != p["payload_hex"]]
            summary.update(n_tx=len(tx_seqs), tx_rows_malformed=tx_bad,
                           rx_not_in_tx=sorted(s for s in seen if (trial, s) not in tx),
                           payload_mismatch=mism,
                           missing_seq=[s for s in tx_seqs if s not in seen])
        trials[trial] = (summary, uniq)
    return packets, info, trials


PACKET_COLS = ("trial", "seq", "flags", "t_tx_pi_s", "host_wall_epoch", "t_rx_pi_s", "resid_ms",
               "pkt_rssi", "pkt_snr", "freq_err_hz", "uno_millis", "payload_hex")


def main(argv=None):
    p = argparse.ArgumentParser(description="Sinkron jam Pi-laptop dari paket LoRa")
    p.add_argument("--rx", required=True, help="CSV dari lora_rx_logger.py")
    p.add_argument("--tx", help="lora_tx.csv sesi atau logs/lora_tx_*.csv (opsional)")
    p.add_argument("--out-dir", help="folder keluaran baru (tanpa ini hanya cetak ringkasan)")
    p.add_argument("--no-drift", action="store_true", help="offset konstan (median), tanpa drift")
    args = p.parse_args(argv)
    packets, info, trials = analyze(args.rx, args.tx, fit_drift=not args.no_drift)
    out = {"rx": str(args.rx), "tx": args.tx, "toa_s": TOA_S, "rx_log": info,
           "n_rx_lines": len(packets), "n_rx_invalid": sum(not p["valid"] for p in packets),
           "trials": {str(k): v[0] for k, v in trials.items()},
           "model": "h_rx = t_tx + ToA + offset + drift*t_tx; ε Uno/Serial/USB masuk offset"}
    text = json.dumps(out, ensure_ascii=False, indent=2)
    print(text)
    if args.out_dir:
        d = Path(args.out_dir)
        d.mkdir(parents=True, exist_ok=False)
        (d / "sync_summary.json").write_text(text + "\n", encoding="utf-8")
        with open(d / "sync_packets.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=PACKET_COLS, extrasaction="ignore")
            w.writeheader()
            for _, uniq in trials.values():
                w.writerows(uniq)
    return 0


if __name__ == "__main__":
    sys.exit(main())
