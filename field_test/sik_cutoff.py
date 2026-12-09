#!/usr/bin/env python3
"""Ground truth "SiK putus" per run (LORA-PROT-001 §2, PG-075).

Putus = selang ketika KEDUANYA terjadi bersamaan selama >= 10 s:
  1. Pi: heartbeat GCS LOST (recorder, heartbeat_events.jsonl), dan
  2. laptop: tlog Mission Planner tidak menerima telemetri UAV.
Putus pertama = putus pertama yang mulai sesudah mark move pertama.

Semua waktu dinyatakan dalam jam Pi (elapsed sesi recorder):
  - selang LOST Pi  = [effective_elapsed_s LOST, elapsed_s RECOVERED) — sama dengan
    waktu LOST pada validasi (last heartbeat + timeout 5 s);
  - selang tlog kosong = [pesan UAV terakhir + timeout, pesan UAV berikutnya), timeout
    sama dengan heartbeat (5 s) agar kedua sisi diperlakukan setara;
  - beberapa tlog (MP tersambung ulang di tengah run) digabung menjadi satu urutan;
  - jam tlog (laptop) -> jam Pi lewat fit lora_sync (host_to_pi) untuk trial sesi.
Pesan dari radio SiK sendiri (RADIO_STATUS, compid 68) dan GCS (sysid 255) bukan
telemetri UAV dan diabaikan.

Contoh:
    venv/bin/python field_test/sik_cutoff.py --session field_test/data/<sesi> \
        --tlog <file>.tlog --sync field_test/results/sync_<sesi>/sync_summary.json \
        --out-dir field_test/results/cutoff_<sesi>
Folder keluaran harus baru. Berkas masukan tidak diubah.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lora_sync  # noqa: E402

MIN_CUTOFF_S = 10.0
TIMEOUT_S = 5.0
RADIO_COMPID = 68
GCS_SYSID = 255


# ---------------------------------------------------------------- masukan sesi Pi
def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def first_move(session):
    moves = [float(e["elapsed_s"]) for e in read_jsonl(Path(session) / "events.jsonl")
             if e.get("phase") == "move"]
    return min(moves) if moves else None


def session_end(session):
    summary = Path(session) / "summary.json"
    if summary.exists():
        return float(json.loads(summary.read_text(encoding="utf-8"))["elapsed_s"])
    return None


def pi_lost_intervals(session, end_s):
    """Selang LOST Pi [mulai, selesai); selang terbuka ditutup di akhir sesi (censored)."""
    out, start = [], None
    for e in read_jsonl(Path(session) / "heartbeat_events.jsonl"):
        if e["event"] == "HEARTBEAT_LOST" and start is None:
            start = float(e.get("effective_elapsed_s", e["elapsed_s"]))
        elif e["event"] == "HEARTBEAT_RECOVERED" and start is not None:
            out.append({"start": start, "end": float(e["elapsed_s"]), "censored": False})
            start = None
    if start is not None:
        out.append({"start": start, "end": end_s if end_s is not None else start, "censored": True})
    return out


# ---------------------------------------------------------------- masukan tlog laptop
def read_tlog(path):
    """-> list (epoch laptop, sysid, compid, tipe) semua pesan MAVLink tlog."""
    from pymavlink import mavutil  # impor di sini agar modul lain tidak bergantung pymavlink
    conn = mavutil.mavlink_connection(str(path), robust_parsing=True)
    msgs = []
    while True:
        m = conn.recv_match()
        if m is None:
            break
        if m.get_type() == "BAD_DATA":
            continue
        msgs.append((float(m._timestamp), m.get_srcSystem(), m.get_srcComponent(), m.get_type()))
    return msgs


def uav_sysid(msgs):
    """sysid UAV = pengirim HEARTBEAT autopilot terbanyak, bukan GCS/radio."""
    c = Counter(s for _, s, comp, t in msgs
                if t == "HEARTBEAT" and s != GCS_SYSID and comp != RADIO_COMPID)
    if not c:
        raise ValueError("tlog tidak memuat HEARTBEAT dari UAV")
    return c.most_common(1)[0][0]


def uav_times(msgs, sysid):
    return sorted(t for t, s, comp, typ in msgs
                  if s == sysid and comp != RADIO_COMPID and typ != "RADIO_STATUS")


def tlog_gap_intervals(times_pi, end_s, timeout_s=TIMEOUT_S):
    """Selang tanpa telemetri UAV (jam Pi). Ekor sesudah pesan terakhir = censored."""
    out = []
    for a, b in zip(times_pi, times_pi[1:]):
        if b - a > timeout_s:
            out.append({"start": a + timeout_s, "end": b, "censored": False})
    if times_pi and end_s is not None and end_s - times_pi[-1] > timeout_s:
        out.append({"start": times_pi[-1] + timeout_s, "end": end_s, "censored": True})
    return out


# ---------------------------------------------------------------- penggabungan
def intersect(a_list, b_list):
    out = []
    for a in a_list:
        for b in b_list:
            s, e = max(a["start"], b["start"]), min(a["end"], b["end"])
            if e > s:
                out.append({"start": s, "end": e, "duration_s": e - s,
                            "censored": (a["censored"] and e == a["end"]) or (b["censored"] and e == b["end"]),
                            "pi_lost_start": a["start"], "tlog_gap_start": b["start"]})
    return sorted(out, key=lambda x: x["start"])


def classify(lost, gaps, move_s, min_s=MIN_CUTOFF_S):
    """Tiap episode LOST Pi diberi alasan; hasil = episode putus + putus pertama sesudah move."""
    both = intersect(lost, gaps)
    episodes = []
    for ep in lost:
        ov = [o for o in both if o["pi_lost_start"] == ep["start"]]
        longest = max(ov, key=lambda o: o["duration_s"]) if ov else None
        if longest is None:
            reason = "LOST_TANPA_TLOG_KOSONG"
        elif longest["duration_s"] < min_s:
            reason = "KEDIP_<10s"
        else:
            reason = "PUTUS"
        episodes.append({"pi_lost_start": ep["start"], "pi_lost_end": ep["end"],
                         "pi_lost_duration_s": ep["end"] - ep["start"], "pi_censored": ep["censored"],
                         "overlap_start": longest["start"] if longest else None,
                         "overlap_duration_s": longest["duration_s"] if longest else 0.0,
                         "overlap_censored": longest["censored"] if longest else None,
                         "after_move": move_s is not None and ep["start"] >= move_s,
                         "reason": reason})
    cutoffs = [o for o in both if o["duration_s"] >= min_s]
    first = next((o for o in cutoffs if move_s is not None and o["start"] >= move_s), None)
    return episodes, cutoffs, first


# ---------------------------------------------------------------- utama
def load_fit(sync_path, trial):
    data = json.loads(Path(sync_path).read_text(encoding="utf-8"))
    trials = data["trials"]
    key = str(trial) if trial is not None else (next(iter(trials)) if len(trials) == 1 else None)
    if key is None or key not in trials:
        raise ValueError(f"trial {trial} tidak ada di {sync_path} (tersedia: {sorted(trials)})")
    return key, trials[key]


def analyze(session, tlog, sync_path, trial=None, min_s=MIN_CUTOFF_S, timeout_s=TIMEOUT_S, sysid=None):
    session = Path(session)
    meta = json.loads((session / "metadata.json").read_text(encoding="utf-8"))
    if trial is None and meta.get("lora"):
        trial = meta["lora"].get("trial")
    trial_key, fit = load_fit(sync_path, trial)
    end_s = session_end(session)
    move_s = first_move(session)

    tlogs = [tlog] if isinstance(tlog, (str, Path)) else list(tlog)
    msgs = sorted(m for t in tlogs for m in read_tlog(t))
    sysid = sysid if sysid is not None else uav_sysid(msgs)
    times_pi = [lora_sync.host_to_pi(t, fit) for t in uav_times(msgs, sysid)]
    in_sess = [t for t in times_pi if 0 <= t <= (end_s if end_s is not None else float("inf"))]
    lost = pi_lost_intervals(session, end_s)
    gaps = tlog_gap_intervals(in_sess, end_s, timeout_s)
    episodes, cutoffs, first = classify(lost, gaps, move_s, min_s)

    span = fit["t_tx_span_s"]
    def extrap(t):
        return t is not None and not (span[0] <= t <= span[1])

    warnings = []
    if not in_sess:
        warnings.append("tidak ada telemetri UAV tlog di dalam rentang sesi (cek file tlog / sinkron)")
    elif in_sess[0] > timeout_s:
        warnings.append(f"telemetri UAV tlog pertama baru pada {in_sess[0]:.1f} s sesi")
    if move_s is None:
        warnings.append("tidak ada mark move; putus pertama tidak dapat ditentukan")
    if first is not None and extrap(first["start"]):
        warnings.append("putus pertama di luar rentang paket sinkron (ekstrapolasi jam)")
    if first is not None and first["censored"]:
        warnings.append("putus pertama belum pulih sampai akhir rekaman (durasi terpotong)")

    return {
        "session": session.name, "tlog": [str(t) for t in tlogs], "sync": str(sync_path), "trial": trial_key,
        "rule": {"min_cutoff_s": min_s, "tlog_timeout_s": timeout_s,
                 "pi_lost_time": "effective_elapsed_s (last heartbeat + timeout)",
                 "first": "putus pertama yang mulai >= mark move pertama"},
        "uav_sysid": sysid, "move_s": move_s, "session_end_s": end_s,
        "n_tlog_msgs": len(msgs), "n_uav_msgs_in_session": len(in_sess),
        "clock": {"offset_s": fit["offset_s"], "drift_ppm": fit["drift_ppm"],
                  "sync_span_s": span, "resid_abs_median_ms": fit["resid_abs_median_ms"],
                  "resid_abs_max_ms": fit["resid_abs_max_ms"],
                  "note": "ketidakpastian pemetaan tlog->Pi ≈ resid sinkron + jitter tetap Uno/USB (tidak terukur terpisah)"},
        "first_cutoff": None if first is None else {
            "start_s": first["start"], "duration_s": first["duration_s"], "censored": first["censored"],
            "pi_lost_start_s": first["pi_lost_start"], "tlog_gap_start_s": first["tlog_gap_start"],
            "extrapolated": extrap(first["start"])},
        "n_cutoffs": len(cutoffs), "cutoffs": cutoffs,
        "pi_lost_episodes": episodes, "tlog_gaps": gaps, "warnings": warnings,
    }


EPISODE_COLS = ("pi_lost_start", "pi_lost_end", "pi_lost_duration_s", "pi_censored", "overlap_start",
                "overlap_duration_s", "overlap_censored", "after_move", "reason")


def main(argv=None):
    p = argparse.ArgumentParser(description="Ground truth SiK putus (Pi LOST + tlog MP kosong >= 10 s)")
    p.add_argument("--session", required=True, help="folder sesi recorder di field_test/data/")
    p.add_argument("--tlog", required=True, nargs="+",
                   help="tlog Mission Planner run ini (lebih dari satu bila MP sempat tersambung ulang)")
    p.add_argument("--sync", required=True, help="sync_summary.json dari lora_sync.py")
    p.add_argument("--trial", type=int, help="trial LoRa (bawaan: dari metadata sesi)")
    p.add_argument("--uav-sysid", type=int, help="sysid UAV (bawaan: deteksi otomatis)")
    p.add_argument("--out-dir", help="folder keluaran baru (tanpa ini hanya cetak ringkasan)")
    args = p.parse_args(argv)
    res = analyze(args.session, args.tlog, args.sync, args.trial, sysid=args.uav_sysid)
    text = json.dumps(res, ensure_ascii=False, indent=2)
    print(text)
    if args.out_dir:
        d = Path(args.out_dir)
        d.mkdir(parents=True, exist_ok=False)
        (d / "cutoff_summary.json").write_text(text + "\n", encoding="utf-8")
        with open(d / "pi_lost_episodes.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=EPISODE_COLS)
            w.writeheader()
            w.writerows(res["pi_lost_episodes"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
