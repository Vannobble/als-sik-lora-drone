"""Analisis offline; tidak menyimpulkan Hard Floor dari data tanpa label lapangan."""

import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from common import PARAMETERS, SCHEMA_VERSION, percentile, radio_raw, radio_values
from common import read_events, read_json, stats, write_json


def load_session(directory, settle_seconds):
    directory = Path(directory).resolve()
    meta = read_json(directory / "metadata.json")
    if meta.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"{directory}: schema tidak didukung")
    end = read_json(directory / "summary.json")
    duration = float(end["elapsed_s"])
    events = read_events(directory / "events.jsonl")
    for event in events:
        if not 0 <= event["elapsed_s"] <= duration:
            raise ValueError(f"{directory}: waktu event di luar sesi")
        if event["state"] not in ("unknown", "usable", "critical", "lost", "recovery"):
            raise ValueError(f"{directory}: label event tidak dikenal")
        if event["phase"] not in ("hold", "move"):
            raise ValueError(f"{directory}: phase tidak dikenal")
    segments = []
    for i, event in enumerate(events):
        stop = events[i + 1]["elapsed_s"] if i + 1 < len(events) else duration
        segments.append({**event, "segment": i, "stop_s": stop,
                         "duration_s": stop - event["elapsed_s"], "rows": []})
    rows, excluded = [], Counter()
    source_ids = set()
    gaps = []
    previous_time = None
    index = -1
    with (directory / "samples.csv").open(newline="", encoding="utf-8") as stream:
        for line, record in enumerate(csv.DictReader(stream), 2):
            try:
                elapsed = float(record["elapsed_s"])
                if not math.isfinite(elapsed):
                    raise ValueError("nilai nonfinite")
                if not 0 <= elapsed <= duration or (previous_time is not None and elapsed < previous_time):
                    raise ValueError("waktu sampel tidak berurutan/di luar sesi")
                source_ids.add((int(record["sysid"]), int(record["compid"]), record["message_type"]))
                if previous_time is not None:
                    gaps.append(elapsed - previous_time)
                previous_time = elapsed
                if (record.get("valid_radio") or "").lower() in ("0", "false"):
                    excluded["invalid_radio"] += 1
                    continue
                # Rekaman lama tidak punya valid_radio: periksa raw jika tersedia.
                if all(record.get(k) not in (None, "") for k in ("rssi", "remrssi", "noise", "remnoise")):
                    raw = radio_raw(record)
                    if 255 in raw.values():
                        excluded["invalid_radio"] += 1
                        continue
                values = {k: float(record[k]) for k in PARAMETERS}
                if not all(math.isfinite(v) for v in values.values()):
                    raise ValueError("nilai nonfinite")
                while index + 1 < len(segments) and segments[index + 1]["elapsed_s"] <= elapsed:
                    index += 1
                if index < 0:
                    excluded["before_first_mark"] += 1
                    continue
                segment = segments[index]
                row = {**values, "elapsed_s": elapsed, "state": segment["state"],
                       "distance_m": segment["distance_m"], "phase": segment["phase"],
                       "session": directory.name, "path": str(directory), "segment": index,
                       "day": meta["day"], "run": meta["run"]}
                segment["rows"].append(row)
                if row["phase"] != "hold":
                    excluded["moving"] += 1
                elif elapsed - segment["elapsed_s"] < settle_seconds:
                    excluded["settling_after_mark"] += 1
                elif row["state"] not in ("usable", "critical"):
                    excluded[row["state"]] += 1
                else:
                    rows.append(row)
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"{directory}/samples.csv:{line}: {exc}") from exc
    if len(source_ids) > 1:
        raise ValueError(f"{directory}: pengirim/tipe radio tercampur {source_ids}")
    heartbeat_path = directory / "heartbeat_events.jsonl"
    heartbeat_events = read_events(heartbeat_path) if heartbeat_path.exists() else []
    if any(not 0 <= event["elapsed_s"] <= duration for event in heartbeat_events):
        raise ValueError(f"{directory}: event heartbeat di luar durasi sesi")
    return {"path": str(directory), "metadata": meta, "summary": end,
            "source": sorted(source_ids), "segments": segments, "rows": rows,
            "excluded": dict(excluded), "gap_stats_s": stats(gaps),
            "heartbeat_events": heartbeat_events}


def evaluate(rows, floors):
    result = {}
    for name in (*PARAMETERS, "OR", "AND", "MAJORITY"):
        tally = {"usable_samples": 0, "usable_triggered": 0,
                 "critical_samples": 0, "critical_triggered": 0,
                 "usable_trigger_episodes": 0}
        previous_key, was_triggered = None, False
        for row in rows:
            flags = {k: row[k] <= floors[k] for k in PARAMETERS}
            if name == "OR":
                triggered = any(flags.values())
            elif name == "AND":
                triggered = all(flags.values())
            elif name == "MAJORITY":
                triggered = sum(flags.values()) >= 3
            else:
                triggered = flags[name]
            state = row["state"]
            tally[f"{state}_samples"] += 1
            tally[f"{state}_triggered"] += int(triggered)
            key = (row["path"], row["segment"], state)
            if key != previous_key:
                was_triggered = False
            if state == "usable" and triggered and not was_triggered:
                tally["usable_trigger_episodes"] += 1
            previous_key, was_triggered = key, triggered
        for state in ("usable", "critical"):
            n = tally[f"{state}_samples"]
            tally[f"{state}_trigger_fraction"] = tally[f"{state}_triggered"] / n if n else None
        result[name] = tally
    return result


def input_manifest(sessions):
    result = []
    for session in sessions:
        for name in ("metadata.json", "events.jsonl", "samples.csv", "summary.json",
                     "heartbeat.csv", "heartbeat_events.jsonl"):
            path = Path(session["path"]) / name
            if not path.exists():
                continue
            result.append({"file": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    return result


def run(args):
    training_paths = [Path(p).resolve() for p in args.sessions]
    validation_paths = [Path(p).resolve() for p in args.validation]
    if len(set(training_paths + validation_paths)) != len(training_paths + validation_paths):
        raise ValueError("Sesi duplikat atau sesi training dan validasi bertumpuk")
    training = [load_session(p, args.settle_seconds) for p in training_paths]
    validation = [load_session(p, args.settle_seconds) for p in validation_paths]
    sessions = training + validation
    signatures = {(s["metadata"]["config_id"], json.dumps(s["metadata"]["units"], sort_keys=True),
                   s["metadata"]["radio_type"], s["metadata"]["local_side"])
                  for s in sessions}
    if len(signatures) != 1:
        raise ValueError("Jangan gabungkan config_id, satuan, radio_type, atau pemetaan sisi berbeda")
    observed_sources = {tuple(source) for s in sessions for source in s["source"]}
    if len(observed_sources) > 1:
        raise ValueError("Pengirim radio berbeda antarsesi; analisis terpisah dahulu")
    train_days = {s["metadata"]["day"] for s in training}
    val_days = {s["metadata"]["day"] for s in validation}
    if train_days & val_days:
        raise ValueError("Validasi harus dari hari berbeda dari hari pembentukan kandidat")
    rows = [r for s in training for r in s["rows"]]
    validation_rows = [r for s in validation for r in s["rows"]]
    groups = {state: [r for r in rows if r["state"] == state] for state in ("usable", "critical")}
    sufficient = all(len(group) >= args.min_samples for group in groups.values())
    warnings = []
    if not sufficient:
        warnings.append(f"Butuh >= {args.min_samples} sampel usable DAN critical pada training. Kandidat tidak dibuat.")
    if not validation_rows:
        warnings.append("Belum ada sampel validasi independen; hasil training bukan bukti generalisasi.")
    elif any(sum(r["state"] == state for r in validation_rows) < args.min_samples
             for state in ("usable", "critical")):
        warnings.append("Validasi belum memiliki minimum sampel usable DAN critical; interpretasi terbatas.")
    if len(train_days | val_days) < 3:
        warnings.append("Data belum mencakup tiga hari berbeda sesuai rancangan proposal.")
    if any(s["summary"].get("error") for s in sessions):
        warnings.append("Ada sesi berakhir dengan error; periksa summary.json dan kelengkapan data.")
    for s in sessions:
        if not any(g["state"] == "critical" and g["rows"] for g in s["segments"]):
            warnings.append(f"{Path(s['path']).name}: tidak memiliki sampel berlabel critical.")
    floors = None
    candidates = []
    if sufficient:
        for q in sorted({50.0, 75.0, 90.0, 95.0, args.critical_percentile}):
            candidate = {k: percentile([r[k] for r in groups["critical"]], q) for k in PARAMETERS}
            candidates.append({"critical_percentile": q, "floors": candidate,
                               "training": evaluate(rows, candidate),
                               "validation": evaluate(validation_rows, candidate)})
            if q == args.critical_percentile:
                floors = candidate
        for key in PARAMETERS:
            usable_low = percentile([r[key] for r in groups["usable"]], 5)
            if floors[key] >= usable_low:
                warnings.append(f"{key}: kandidat >= P05 usable; ada overlap, periksa false trigger dan pemisahan kelas.")
    report = {
        "schema_version": SCHEMA_VERSION, "status": "candidate_only" if sufficient else "insufficient_labels",
        "config_id": training[0]["metadata"]["config_id"],
        "units": training[0]["metadata"]["units"],
        "method": "pooled critical percentile; BAD jika sample <= floor; tidak memakai data lost",
        "critical_percentile": args.critical_percentile, "settle_seconds": args.settle_seconds,
        "min_samples_per_class": args.min_samples, "training_days": sorted(train_days),
        "validation_days": sorted(val_days), "warnings": warnings,
        "training_distributions": {state: {k: stats([r[k] for r in group]) for k in PARAMETERS}
                                   for state, group in groups.items()},
        "floors": floors, "candidates": candidates,
        "training_evaluation": evaluate(rows, floors) if floors else None,
        "validation_evaluation": evaluate(validation_rows, floors) if floors else None,
        "sessions": [{"path": s["path"], "role": "training" if Path(s["path"]) in training_paths else "validation",
                       "samples_used": len(s["rows"]), "excluded": s["excluded"],
                      "gap_stats_s": s["gap_stats_s"], "summary": s["summary"],
                      "heartbeat_events": s["heartbeat_events"]} for s in sessions],
        "inputs": input_manifest(sessions),
    }
    # Per hari agar pooling sampel tidak menyembunyikan variasi antarpengujian.
    report["critical_candidates_by_day"] = {
        day: {k: percentile([r[k] for r in groups["critical"] if r["day"] == day],
                            args.critical_percentile) for k in PARAMETERS} for day in sorted(train_days)}
    out = Path(args.outdir).resolve()
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "analysis.json", report)
    write_point_table(out / "points.csv", sessions, args.settle_seconds)
    if floors:
        write_json(out / "hard_floor_candidate.json", {
            "schema_version": SCHEMA_VERSION, "status": "candidate_only", "floors": floors,
            "units": report["units"], "config_id": report["config_id"],
            "critical_percentile": args.critical_percentile,
            "training_sessions": [s["path"] for s in training],
            "validation_sessions": [s["path"] for s in validation]})
        names = ("HARD_FLOOR_RSSI", "HARD_FLOOR_REMRSSI", "HARD_FLOOR_SNR_LOCAL", "HARD_FLOOR_SNR_REMOTE")
        snippet = ["# KANDIDAT karakterisasi, bukan hasil validasi otomatis.",
                   "# RSSI raw; SNR = RSSI_raw - noise_raw, cocok dengan src/signal_processor.py.",
                   "# Jangan gunakan angka SNR ini pada pipeline yang membaginya dengan 1.9."]
        snippet += [f"{name} = {floors[key]!r}" for name, key in zip(names, PARAMETERS)]
        (out / "candidate_config.txt").write_text("\n".join(snippet) + "\n", encoding="utf-8")
    (out / "REPORT.md").write_text(markdown_report(report), encoding="utf-8")
    if args.plot:
        plot_sessions(out, sessions, floors)
    print(f"Hasil: {out}/REPORT.md\nStatus: {report['status']}")
    for warning in warnings:
        print(f"- {warning}")
    return 0


def write_point_table(path, sessions, settle_seconds):
    fields = ["session", "day", "run", "segment", "distance_m", "phase", "state",
              "start_s", "stop_s", "duration_s", "radio_samples", "used_samples", "note"]
    fields += [f"{k}_{stat}" for k in PARAMETERS for stat in ("min", "median", "p95", "max")]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for s in sessions:
            for g in s["segments"]:
                selected = [r for r in s["rows"] if r["segment"] == g["segment"]]
                row = {"session": Path(s["path"]).name, "day": s["metadata"]["day"],
                       "run": s["metadata"]["run"], "segment": g["segment"],
                       "distance_m": g["distance_m"], "phase": g["phase"], "state": g["state"],
                       "start_s": g["elapsed_s"], "stop_s": g["stop_s"], "duration_s": g["duration_s"],
                       "radio_samples": len(g["rows"]), "used_samples": len(selected), "note": g["note"]}
                # Statistik deskriptif setelah settling, termasuk lost/recovery (tidak untuk fitting).
                values = [r for r in g["rows"] if r["elapsed_s"] - g["elapsed_s"] >= settle_seconds]
                for k in PARAMETERS:
                    st = stats([r[k] for r in values])
                    row.update({f"{k}_{name}": st.get(name) for name in ("min", "median", "p95", "max")})
                writer.writerow(row)


def markdown_report(report):
    lines = ["# Laporan karakterisasi SiK 433 MHz", "", f"Status: **{report['status']}**", "",
             "## Metode", report["method"], "",
             f"Kandidat utama: persentil {report['critical_percentile']:g} sampel critical pada training.",
              "Persentil ini kandidat operasional yang harus dilaporkan dan divalidasi, bukan batas final otomatis.",
             "RSSI/REMRSSI tetap raw; SNR lokal/remote berupa selisih raw, bukan dB terkalibrasi.", "",
             "## Catatan data"]
    lines += [f"- {w}" for w in report["warnings"]] or ["- Lihat manifest dan tabel per titik."]
    lines += ["", "## Kesehatan akuisisi dan heartbeat GCS",
              "| Sesi | RF tercatat | RF invalid | HB diterima (nonduplikat) | LOST | Pulih |",
              "|---|---:|---:|---:|---:|---:|"]
    for session in report["sessions"]:
        summary = session["summary"]
        hb = summary.get("heartbeat", {})
        lines.append(f"| {Path(session['path']).name} | {summary.get('samples', 'N/A')} | "
                     f"{summary.get('invalid_radio', 'N/A')} | {hb.get('accepted_messages', 'N/A')} | "
                     f"{hb.get('loss_episodes', 'N/A')} | {hb.get('recoveries', 'N/A')} |")
        for event in session["heartbeat_events"]:
            if event["event"] in ("HEARTBEAT_LOST", "HEARTBEAT_RECOVERED"):
                lines.append(f"\n- {Path(session['path']).name}: {event['event']} teramati "
                             f"pada t={event['elapsed_s']:.3f}s; "
                             f"waktu efektif={event['effective_elapsed_s']:.3f}s.")
    lines += ["", "Event heartbeat bersifat acuan komunikasi pada arah GCS→sisi sniff. "
              "Tidak otomatis melabeli zona praputus, memicu LoRa, atau menggantikan mark jarak. "
              "N/A berarti rekaman lama belum memiliki monitor heartbeat ini."]
    if report["floors"]:
        lines += ["", "## Kandidat", "| Parameter | Floor (raw / selisih raw) |",
                  "|---|---:|"]
        lines += [f"| {k} | {v:.6f} |" for k, v in report["floors"].items()]
        for role in ("training", "validation"):
            lines += ["", f"## Evaluasi {role}",
                      "| Aturan | Sampel usable | Fraksi usable terpicu | Sampel critical | Fraksi critical terpicu | Episode usable terpicu |",
                      "|---|---:|---:|---:|---:|---:|"]
            for name, st in report[f"{role}_evaluation"].items():
                def fmt(value):
                    return "N/A" if value is None else f"{value:.3f}"
                lines.append(f"| {name} | {st['usable_samples']} | {fmt(st['usable_trigger_fraction'])} | "
                             f"{st['critical_samples']} | {fmt(st['critical_trigger_fraction'])} | "
                             f"{st['usable_trigger_episodes']} |")
    lines += ["", "## Interpretasi",
              "- Fraksi di atas berbasis sampel yang berkorelasi; bukan probabilitas independen atau confidence interval.",
              "- Episode = awal rangkaian kondisi <= floor di dalam segmen usable; bukan jumlah switching perangkat nyata.",
              "- Statistik critical menilai label kondisi link keseluruhan, bukan bukti tiap parameter menyebabkan degradasi.",
              "- Periksa kandidat per hari, overlap usable/critical, jumlah sampel dan variasi setiap parameter di analysis.json.",
              "- Bila satu parameter tidak berubah ketika link kritis, floor individualnya mungkin tidak memisahkan kelas.",
              "- Jeda RADIO_STATUS adalah kesehatan akuisisi, bukan bukti tunggal link UAV-GCS putus.",
              "- Lost tanpa sampel tetap tampil di points.csv dengan durasi dan jumlah 0; tidak diisi nol buatan.",
              "- Detection/switching latency tidak dihitung dari label operator; butuh ground truth waktu dan penerima LoRa tersinkron.",
              "- Tidak ada nilai src/config.py yang diubah otomatis.", ""]
    return "\n".join(lines)


def plot_sessions(out, sessions, floors):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    colors = {"usable": "green", "critical": "orange", "lost": "red", "unknown": "gray", "recovery": "blue"}
    for n, session in enumerate(sessions, 1):
        fig, axes = plt.subplots(4, 1, figsize=(12, 10), sharex=True)
        for ax, key in zip(axes, PARAMETERS):
            for g in session["segments"]:
                rows = g["rows"]
                ax.scatter([r["elapsed_s"] for r in rows], [r[key] for r in rows], s=4,
                           color=colors[g["state"]])
                ax.axvspan(g["elapsed_s"], g["stop_s"], color=colors[g["state"]], alpha=0.08)
            for event in session["heartbeat_events"]:
                if event["event"] in ("HEARTBEAT_LOST", "HEARTBEAT_RECOVERED"):
                    ax.axvline(event["effective_elapsed_s"],
                               color="red" if event["event"] == "HEARTBEAT_LOST" else "blue",
                               linestyle=":", alpha=0.7)
            if floors:
                ax.axhline(floors[key], color="black", linestyle="--", label="candidate floor")
                ax.legend(loc="upper right")
            ax.set_ylabel(key + " (raw)")
            ax.grid(alpha=0.2)
        axes[-1].set_xlabel("elapsed_s (monotonic)")
        fig.suptitle(Path(session["path"]).name + " | green=usable orange=critical red=lost blue=recovery gray=unknown")
        fig.tight_layout()
        fig.savefig(out / f"timeline_{n:02d}.png", dpi=130)
        plt.close(fig)


def inspect(args):
    """Log lama tanpa anotasi: statistik deskriptif saja, bukan fitting floor."""
    counts = Counter()
    values = []
    invalid = 0
    with Path(args.jsonl).open(encoding="utf-8") as stream:
        for line, text in enumerate(stream, 1):
            if not text.strip():
                continue
            try:
                record = json.loads(text)
                counts[record["type"]] += 1
                if record["type"] == args.radio_type:
                    try:
                        values.append(radio_values(record["data"]))
                    except (ValueError, KeyError, TypeError):
                        invalid += 1
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"{args.jsonl}:{line}: {exc}") from exc
    print(json.dumps({"messages": dict(counts), "radio_type": args.radio_type,
                      "invalid_radio": invalid,
                      "statistics": {k: stats([r[k] for r in values]) for k in PARAMETERS},
                      "note": "Tanpa label lapangan: tidak menghasilkan Hard Floor."}, indent=2))
    return 0
