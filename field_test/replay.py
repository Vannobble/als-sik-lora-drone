"""Replay offline bertimestamp dan sweep OFAT; tidak mengendalikan perangkat."""

import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import sys
import time

from common import PARAMETERS, radio_values, read_events, read_json, write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.evaluator import AlsEvaluator


def load_recording(directory):
    directory = Path(directory).resolve()
    meta, summary = read_json(directory / "metadata.json"), read_json(directory / "summary.json")
    if meta.get("schema_version") != 1:
        raise ValueError("Replay hanya mendukung rekaman schema_version 1")
    units = meta["units"]
    if any(units.get(p) != ("raw" if p in ("rssi", "remrssi") else "raw_difference") for p in PARAMETERS):
        raise ValueError("Replay memerlukan RSSI raw dan SNR selisih raw")
    duration = float(summary["elapsed_s"])
    if not math.isfinite(duration) or duration < 0:
        raise ValueError("Durasi sesi tidak valid")
    marks = read_events(directory / "events.jsonl")
    hb_path = directory / "heartbeat_events.jsonl"
    heartbeat = read_events(hb_path) if hb_path.exists() else []
    timeline = []
    for kind, events in (("mark", marks), ("heartbeat", heartbeat)):
        for event in events:
            elapsed = float(event["elapsed_s"])
            if not math.isfinite(elapsed) or not 0 <= elapsed <= duration:
                raise ValueError(f"Waktu {kind} di luar sesi")
            timeline.append((elapsed, 0, kind, event))
    previous = -1.0
    sources = set()
    with (directory / "samples.csv").open(newline="", encoding="utf-8") as stream:
        for number, row in enumerate(csv.DictReader(stream), 2):
            elapsed = float(row["elapsed_s"])
            if not math.isfinite(elapsed) or not previous <= elapsed <= duration or elapsed < 0:
                raise ValueError(f"samples.csv:{number}: waktu tidak berurutan/di luar sesi")
            previous = elapsed
            sources.add((row["sysid"], row["compid"], row["message_type"]))
            reason = ""
            try:
                values = radio_values(row)
                if str(row.get("valid_radio", "1")).lower() in ("0", "false"):
                    raise ValueError(row.get("invalid_reason") or "invalid_radio")
            except (ValueError, TypeError, KeyError) as exc:
                values, reason = None, str(exc)
            timeline.append((elapsed, 1, "radio", {"values": values, "invalid_reason": reason}))
    if len(sources) > 1:
        raise ValueError("Sumber/tipe radio tercampur dalam sesi")
    timeline.append((duration, 2, "end", {}))
    timeline.sort(key=lambda item: (item[0], item[1]))
    names = ["metadata.json", "summary.json", "samples.csv", "events.jsonl", "heartbeat_events.jsonl"]
    manifest = [{"file": str(directory / n), "sha256": hashlib.sha256((directory / n).read_bytes()).hexdigest()}
                for n in names if (directory / n).exists()]
    return {"directory": directory, "metadata": meta, "summary": summary, "timeline": timeline,
            "inputs": manifest, "heartbeat_available": hb_path.exists()}


def play_timeline(timeline, realtime=False, speed=1.0, clock=time.monotonic, sleep=time.sleep):
    """Jeda mengikuti elapsed_s asli, termasuk event dalam gap dan ekor tanpa RF."""
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("Kecepatan replay harus finite > 0")
    started = clock()
    for item in timeline:
        if realtime:
            delay = started + item[0] / speed - clock()
            if delay > 0:
                sleep(delay)
        yield item


def parameter_sets(alpha, beta, u, sweep):
    if not sweep:
        return [(alpha, beta, u)]
    # One-factor-at-a-time, bukan Cartesian product seluruh parameter.
    values = {(alpha, beta, u)}
    values.update((a, beta, u) for a in (0.05, 0.10, 0.125, 0.20))
    values.update((alpha, b, u) for b in (0.10, 0.20, 0.25))
    values.update((alpha, beta, v) for v in (1.0, 2.0, 3.0, 4.0))
    return sorted(values)


def load_floors(path, recordings):
    if path is None:
        return None, None
    path = Path(path).expanduser().resolve()
    config = read_json(path)
    if "floors" not in config or "units" not in config or "config_id" not in config:
        raise ValueError("Berkas floor harus memuat floors, units, config_id; lihat replay_floors.example.json")
    for recording in recordings:
        meta = recording["metadata"]
        if config["config_id"] != meta["config_id"]:
            raise ValueError("config_id floor berbeda dari rekaman")
        if any(config["units"].get(p) != meta["units"].get(p) for p in PARAMETERS):
            raise ValueError("Satuan floor berbeda dari rekaman")
    return config["floors"], {"file": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                              "status": config.get("status", "unspecified")}


def run(args):
    paths = [Path(p).resolve() for p in args.sessions]
    if len(paths) != len(set(paths)):
        raise ValueError("Sesi replay duplikat")
    recordings = [load_recording(p) for p in paths]
    if not math.isfinite(args.baseline_seconds) or args.baseline_seconds < 0:
        raise ValueError("Baseline harus finite >= 0")
    if not math.isfinite(args.speed) or args.speed <= 0:
        raise ValueError("Kecepatan replay harus finite > 0")
    floors, floor_manifest = load_floors(args.floors, recordings)
    configs = []
    for (a, b, u), mode, combination in itertools.product(
            parameter_sets(args.alpha, args.beta, args.u, args.sweep), args.modes, args.combinations):
        config = {"alpha": a, "beta": b, "u": u, "mode": mode, "combination": combination, "floors": floors}
        AlsEvaluator(**config)  # Validasi semua konfigurasi sebelum membuat hasil.
        if config not in configs:
            configs.append(config)
    out = Path(args.outdir).expanduser().resolve()
    if any(out == p or p in out.parents for p in paths):
        raise ValueError("Hasil replay harus di luar direktori data sumber")
    out.mkdir(parents=True, exist_ok=False)
    trace_fields = ["session", "config", "elapsed_s", "valid", "reason", "manual_state", "phase",
                    "distance_m", "heartbeat_status", "label_conflict", "remote_zero", "armed", "ready",
                    "decision", "first_trigger", "latched"]
    for p in PARAMETERS:
        trace_fields += [p, p + "_threshold", p + "_estimated_before", p + "_estimated_after",
                         p + "_deviation_before", p + "_deviation_after", p + "_ewma_bad", p + "_floor_bad"]
    summaries, input_manifest = [], []
    with (out / "decisions.csv").open("x", newline="", encoding="utf-8") as trace, \
         (out / "timeline.jsonl").open("x", encoding="utf-8") as events, \
         (out / "triggers.jsonl").open("x", encoding="utf-8") as triggers:
        writer = csv.DictWriter(trace, fieldnames=trace_fields)
        writer.writeheader()
        for recording in recordings:
            directory = recording["directory"]
            input_manifest.extend(recording["inputs"])
            engines = [AlsEvaluator(**c) for c in configs]  # Reset tiap sesi/percobaan.
            counters = [{"session": directory.name, "config": i, "samples": 0, "valid_samples": 0,
                         "incomplete_samples": 0, "armed_decisions": 0, "bad_decisions": 0,
                         "first_trigger_elapsed_s": None, "trigger_manual_state": None,
                         "trigger_heartbeat_status": None, "trigger_distance_m": None}
                        for i in range(len(configs))]
            state, phase, distance = "unknown", "unknown", None
            heartbeat = "WAITING" if recording["heartbeat_available"] else "UNKNOWN"
            conflicts, remote_zeros, baseline_lost = 0, 0, False
            for elapsed, _, kind, payload in play_timeline(recording["timeline"], args.realtime, args.speed):
                if kind == "mark":
                    state, phase, distance = payload["state"], payload["phase"], payload["distance_m"]
                elif kind == "heartbeat":
                    if payload["event"] in ("HEARTBEAT_CONNECTED", "HEARTBEAT_RECOVERED"):
                        heartbeat = "CONNECTED"
                    elif payload["event"] == "HEARTBEAT_LOST":
                        heartbeat = "LOST"
                        baseline_lost = baseline_lost or elapsed < args.baseline_seconds
                if kind != "radio":
                    events.write(json.dumps({"session": directory.name, "kind": kind, "elapsed_s": elapsed,
                                             "data": payload}, ensure_ascii=False) + "\n")
                    continue
                values = payload["values"]
                remote_zero = bool(values is not None and values["remrssi"] == values["remnoise"] == 0)
                conflict = state == "usable" and heartbeat == "LOST"
                conflicts += int(conflict)
                remote_zeros += int(remote_zero)
                for i, engine in enumerate(engines):
                    result = engine.evaluate({p: values[p] for p in PARAMETERS} if values is not None else {},
                                             armed=elapsed >= args.baseline_seconds)
                    counter = counters[i]
                    counter["samples"] += 1
                    counter["valid_samples" if result.valid else "incomplete_samples"] += 1
                    armed_decision = result.valid and result.armed and result.ready
                    counter["armed_decisions"] += int(armed_decision)
                    counter["bad_decisions"] += int(armed_decision and result.decision.switch)
                    if result.first_trigger:
                        counter.update(first_trigger_elapsed_s=elapsed, trigger_manual_state=state,
                                       trigger_heartbeat_status=heartbeat, trigger_distance_m=distance)
                        triggers.write(json.dumps({"session": directory.name, "config": i, "elapsed_s": elapsed,
                                                  "event": "LOGICAL_TRIGGER_ONLY", "manual_state": state,
                                                  "heartbeat_status": heartbeat, "distance_m": distance}) + "\n")
                    if not args.sweep:
                        row = {"session": directory.name, "config": i, "elapsed_s": elapsed,
                               "valid": result.valid, "reason": payload["invalid_reason"] or result.reason,
                               "manual_state": state, "phase": phase, "distance_m": distance,
                               "heartbeat_status": heartbeat, "label_conflict": conflict, "remote_zero": remote_zero,
                               "armed": result.armed, "ready": result.ready,
                               "decision": result.decision.link_status_str if result.valid else "INCOMPLETE",
                               "first_trigger": result.first_trigger, "latched": result.latched}
                        for p in PARAMETERS:
                            if values is not None:
                                row[p] = values[p]
                            if result.valid:
                                e = result.ewma[p]
                                row.update({p + "_threshold": e.threshold, p + "_estimated_before": e.estimated_before,
                                            p + "_estimated_after": e.estimated, p + "_deviation_before": e.deviation_before,
                                            p + "_deviation_after": e.deviation, p + "_ewma_bad": e.is_bad,
                                            p + "_floor_bad": result.hard_floor[p].is_bad if p in result.hard_floor else ""})
                        writer.writerow(row)
            for counter in counters:
                counter.update(remote_zero_samples=remote_zeros, usable_while_hb_lost_samples=conflicts,
                               baseline_contains_lost=baseline_lost,
                               baseline_has_samples_after=any(
                                   t >= args.baseline_seconds and kind == "radio" and data["values"] is not None
                                   for t, _, kind, data in recording["timeline"]))
            summaries.extend(counters)
    # Verifikasi input tidak berubah selama replay.
    if not all(hashlib.sha256(Path(m["file"]).read_bytes()).hexdigest() == m["sha256"] for m in input_manifest):
        raise ValueError("Data sumber berubah selama replay; hasil tidak boleh dipakai")
    report = {"status": "offline_descriptive_only", "hardware_output": False,
              "baseline_seconds": args.baseline_seconds, "realtime": args.realtime, "speed": args.speed,
              "sweep": "OFAT" if args.sweep else None, "configs": configs, "results": summaries,
              "floor_input": floor_manifest, "inputs": input_manifest,
              "limitations": ["Tidak melabel ulang data atau memilih konfigurasi terbaik otomatis.",
                              "Heartbeat dan label hanya konteks; tidak masuk keputusan RF.",
                              "Remote nol lolos format tetapi bukan bukti pengukuran segar.",
                              "Baseline berdasarkan waktu bukan jaminan komunikasi normal.",
                              "Tidak menghitung latency t0/LoRa atau false positive tervalidasi dari label bermasalah."]}
    write_json(out / "replay.json", report)
    with (out / "summary.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(summaries[0]))
        writer.writeheader()
        writer.writerows(summaries)
    lines = ["# Evaluasi ALS offline", "", "Status: offline_descriptive_only; keluaran perangkat keras tidak diaktifkan.",
             f"Konfigurasi: {len(configs)}; sesi: {len(recordings)}; baseline: {args.baseline_seconds:g} detik.", "",
             "| Sesi | Config | Trigger pertama (elapsed_s) | HB saat trigger | Konflik usable/LOST |",
             "|---|---:|---:|---|---:|"]
    for r in summaries:
        lines.append(f"| {r['session']} | {r['config']} | {r['first_trigger_elapsed_s']} | "
                     f"{r['trigger_heartbeat_status']} | {r['usable_while_hb_lost_samples']} |")
    lines += ["", "## Batas interpretasi", *["- " + s for s in report["limitations"]], "",
              "decisions.csv berisi trace penuh kecuali pada --sweep (hanya header; ringkasan di summary.csv).",
              "Waktu trigger adalah waktu logis di rekaman, bukan latency switching fisik."]
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Replay selesai: {out}\n{len(configs)} konfigurasi × {len(recordings)} sesi; tanpa output LoRa.")
    return 0
