"""Log-derived, explicitly synthetic robustness tests; no hardware or raw edits."""

import csv
import hashlib
import itertools
import json
import math
from collections import Counter
from pathlib import Path
import statistics

from common import PARAMETERS, radio_values, read_events, write_json
from replay import AlsEvaluator, load_floors, load_recording, parameter_sets


SCENARIOS = (
    "control", "spike_down_local", "spike_down_all", "spike_up_all",
    "burst_down_5", "ramp_down_30", "sustained_down_60",
    "drop_recovery_drop", "RF_gap_10s", "invalid_255_3", "remote_zero_5",
    "spike_during_warmup", "ramp_to_floor_slow", "ramp_to_floor_fast",
)
RAW = ("rssi", "remrssi", "noise", "remnoise")
# PG-061: gradual decline to below the locked Hard Floor at field-observed rates
# (Eval 1 ~0.2-0.3, Eval 2 ~1.2 raw per RF sample). Rates are fixture choices taken from
# descriptive field measurements, not fitted on evaluation outcomes.
RAMP_TO_FLOOR = {"ramp_to_floor_slow": 0.3, "ramp_to_floor_fast": 1.2}
RAMP_FLOOR_MARGIN = 15
RAMP_FLOOR_HOLD = 60


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def update_values(row):
    """Recompute SNR from raw; never pass a 255 sentinel to the evaluator."""
    try:
        values = radio_values(row)
    except ValueError as exc:
        row.update(valid_radio=False, invalid_reason=str(exc), snr_local=None, snr_remote=None)
        return
    row.update({p: values[p] for p in PARAMETERS})
    row.update(valid_radio=True, invalid_reason="")


def build_base(recording, floors, baseline_samples=360, tail_samples=120):
    """Tile an explicitly marked near block, with documented artificial floor clearance.

    Baseline length is chosen for the synthetic fixture, not inferred as a new
    field criterion. This is not a reconstructed observation or an independent run.
    """
    if baseline_samples < 4 or baseline_samples % 2 or tail_samples < 90:
        raise ValueError("Baseline sintetis harus genap >=4; tail >=90 sampel")
    directory = recording["directory"]
    marks = read_events(directory / "events.jsonl")
    if not marks or marks[0]["phase"] != "hold":
        raise ValueError("Sumber harus mempunyai mark awal hold dekat")
    first = marks[0]
    if first["distance_m"] != 0:
        raise ValueError("Fixture memerlukan blok bertanda awal 0 m; bukan asumsi semua sesi normal")
    move = next((m for m in marks if m["phase"] == "move"), None)
    if move is None or move["elapsed_s"] <= first["elapsed_s"]:
        raise ValueError("Batas akhir blok awal tidak tersedia")
    stop = move["elapsed_s"]
    # Select a source pattern before the last HB preceding loss, without using HB as
    # an extra RF trigger/gate. The entire output remains artificial regardless.
    for _, _, kind, event in recording["timeline"]:
        if kind == "heartbeat" and event.get("event") == "HEARTBEAT_LOST":
            stop = min(stop, event.get("last_heartbeat_elapsed_s",
                                      event.get("effective_elapsed_s", event["elapsed_s"])))
            break
    if stop <= first["elapsed_s"]:
        raise ValueError("Tidak tersedia blok awal bertanda sebelum LOST untuk pola fixture")
    with (directory / "samples.csv").open(newline="", encoding="utf-8") as stream:
        source = []
        for row in csv.DictReader(stream):
            if not first["elapsed_s"] <= float(row["elapsed_s"]) < stop:
                continue
            if str(row.get("valid_radio", "1")).lower() in ("0", "false"):
                continue
            try:
                radio_values(row)
            except ValueError:
                continue
            source.append({"source_elapsed_s": float(row["elapsed_s"]),
                           **{p: float(row[p]) for p in RAW}})
    if len(source) < 2:
        raise ValueError("Blok awal memerlukan >=2 sampel RF valid")
    gaps = [b["source_elapsed_s"] - a["source_elapsed_s"] for a, b in zip(source, source[1:])]
    positive_gaps = [g for g in gaps if g > 0]
    if not positive_gaps:
        raise ValueError("Interval positif sumber tidak tersedia")
    # Preserve source raw relationships and within-block fluctuation; lift the
    # synthetic baseline so HF behavior can be probed without assuming real
    # source near samples were above the locked floor.
    offsets = {}
    for signal, noise, snr in (("rssi", "noise", "snr_local"), ("remrssi", "remnoise", "snr_remote")):
        offsets[signal] = math.ceil(max(0, floors[signal] + 10 - min(r[signal] for r in source),
            floors[snr] + 10 - min(r[signal] - r[noise] for r in source)))
        if max(r[signal] for r in source) + offsets[signal] > 254:
            raise ValueError("Lift baseline tidak muat dalam raw 0..254; jangan clamp baseline diam-diam")
    rows, elapsed = [], 0.0
    for i in range(baseline_samples + tail_samples):
        raw = source[i % len(source)]
        row = {"sample_index": i, "elapsed_s": elapsed,
               "source_elapsed_s": raw["source_elapsed_s"], "synthetic": True,
               **{p: raw[p] + offsets.get(p, 0) for p in RAW}}
        update_values(row)
        rows.append(row)
        elapsed += positive_gaps[i % len(positive_gaps)]
    provenance = {"source_session": directory.name, "source_block_start_s": first["elapsed_s"],
        "source_block_stop_s": stop, "source_block_stop_rule": "earlier of first move mark / last HB before first LOST; source pattern only, not proof of normality",
        "source_block_valid_RF": len(source),
        "baseline_samples": baseline_samples, "warmup_samples": baseline_samples // 2,
        "tail_samples": tail_samples, "raw_signal_lift": offsets, "floor_clearance_minimum": 10,
        "time_construction": "tile positive RF intervals from marked source block; rebase to zero",
        "signal_construction": "tile raw source block, add fixed RSSI/REMRSSI offsets; recompute SNR",
        "source_normality_proven": False, "independent_field_validation": False,
        "baseline_is_artificial_floor_clear_control": True,
        "limitations": "tiling adds seams/periodicity; lift changes absolute RF; no physical-channel model"}
    return rows, provenance


def ramp_floor_plan(base, floors, baseline_samples, rate):
    """Plan a linear RSSI/REMRSSI decline until every indicator is nominally below HF.

    Nominal level = median of the constructed baseline per indicator. The reference
    index is the first ramp step whose cumulative drop brings all four nominal levels
    to <= floor; it is a known synthetic reference, not a field t0.
    """
    if floors is None:
        raise ValueError("Skenario ramp ke Hard Floor memerlukan floors eksplisit")
    levels = {p: statistics.median(r[p] for r in base[:baseline_samples] if r["valid_radio"])
              for p in PARAMETERS}
    need = {p: levels[p] - floors[p] for p in PARAMETERS}
    total = max(need.values()) + RAMP_FLOOR_MARGIN
    ramp = math.ceil(total / rate)
    amounts = [round(rate * (i + 1)) for i in range(ramp)]
    reference = next(i for i, a in enumerate(amounts) if a >= max(need.values()))
    return {"rate": rate, "nominal_levels": levels, "drop_needed": need, "total_drop": round(total),
            "ramp_samples": ramp, "hold_samples": RAMP_FLOOR_HOLD, "tail_samples": ramp + RAMP_FLOOR_HOLD,
            "reference_offset": reference, "amounts": amounts}


def make_scenario(base, name, baseline_samples, floors=None):
    if name not in SCENARIOS:
        raise ValueError("Skenario sintetis tidak dikenal")
    plan = None
    if name in RAMP_TO_FLOOR:
        plan = ramp_floor_plan(base, floors, baseline_samples, RAMP_TO_FLOOR[name])
        if len(base) < baseline_samples + plan["tail_samples"]:
            raise ValueError("Ekor baseline terlalu pendek untuk ramp ke Hard Floor; bangun base dengan tail_samples dari ramp_floor_plan")
    rows = [dict(r) for r in base]
    if plan:  # end at ramp + hold; no artificial recovery from a longer shared tail
        rows = rows[:baseline_samples + plan["tail_samples"]]
    start = baseline_samples if name != "spike_during_warmup" else baseline_samples // 4
    injection_t0 = rows[start]["elapsed_s"] if name != "control" else None
    affected, changed, removed = [], [], []
    for row in rows:
        i = row["sample_index"] - start
        amount, local_only = 0, False
        if name == "spike_down_local" and i == 0:
            amount, local_only = -40, True
        elif name in ("spike_down_all", "spike_during_warmup") and i == 0:
            amount = -40
        elif name == "spike_up_all" and i == 0:
            amount = 40
        elif name == "burst_down_5" and 0 <= i < 5:
            amount = -40
        elif name == "ramp_down_30" and 0 <= i < 30:
            amount = -round(60 * (i + 1) / 30)
        elif name == "sustained_down_60" and 0 <= i < 60:
            amount = -60
        elif name == "drop_recovery_drop" and (0 <= i < 5 or 65 <= i < 70):
            amount = -60
        elif plan and 0 <= i < plan["ramp_samples"]:
            amount = -plan["amounts"][i]
        elif plan and plan["ramp_samples"] <= i < plan["tail_samples"]:
            amount = -plan["total_drop"]
        if amount:
            for p in (("rssi",) if local_only else ("rssi", "remrssi")):
                row[p] = min(254, max(0, row[p] + amount))
            changed.append(row["sample_index"])
        if name == "invalid_255_3" and 0 <= i < 3:
            row["rssi"] = 255
            changed.append(row["sample_index"])
        if name == "remote_zero_5" and 0 <= i < 5:
            row["remrssi"] = row["remnoise"] = 0
            changed.append(row["sample_index"])
        update_values(row)
        if row["sample_index"] in changed:
            affected.append(row["elapsed_s"])
    if name == "RF_gap_10s":
        removed = [r["sample_index"] for r in rows if injection_t0 <= r["elapsed_s"] < injection_t0 + 10]
        affected = [r["elapsed_s"] for r in rows if r["sample_index"] in removed]
        rows = [r for r in rows if r["sample_index"] not in removed]
    meta = {"data_kind": "SYNTHETIC_LOG_DERIVED", "scenario": name,
        "injection_t0_s": injection_t0, "changed_sample_indices": changed,
        "removed_sample_indices": removed, "last_affected_s": max(affected) if affected else None,
        "amplitude_raw": 40 if "spike" in name or name == "burst_down_5" else
            60 if name in ("ramp_down_30", "sustained_down_60", "drop_recovery_drop") else
            (plan["total_drop"] if plan else None),
        "drop_recovery_drop_second_start_index": baseline_samples + 65 if name == "drop_recovery_drop" else None,
        "gap_duration_s": 10 if name == "RF_gap_10s" else None,
        "ramp_rate_raw_per_sample": plan["rate"] if plan else None,
        "ramp_samples": plan["ramp_samples"] if plan else None,
        "hold_samples": plan["hold_samples"] if plan else None,
        "ramp_total_drop_raw": plan["total_drop"] if plan else None,
        "ramp_nominal_levels": plan["nominal_levels"] if plan else None,
        "ramp_drop_needed_to_floor": plan["drop_needed"] if plan else None,
        "floor_crossing_reference_index": start + plan["reference_offset"] if plan else None,
        "floor_crossing_reference_s": rows[start + plan["reference_offset"]]["elapsed_s"] if plan else None,
        "floor_crossing_reference_rule": "first ramp step where cumulative drop brings all four nominal baseline medians to <= HF; synthetic reference, not field t0" if plan else None,
        "heartbeat_model": "not simulated; no HB trigger or fabricated observed LOST",
        "physical_LoRa_latency_available": False}
    return rows, meta


def configurations(floors, reference_only=False):
    result = []
    for mode in ("A", "B", "C"):
        sets = parameter_sets(.125, .25, 4, not reference_only) if mode != "B" else [(.125, .25, 4)]
        for (alpha, beta, u), voting in itertools.product(sets, ("OR", "AND", "MAJORITY")):
            result.append(dict(mode=mode, combination=voting, alpha=alpha, beta=beta, u=u, floors=floors))
    return result


def evaluate_scenario(rows, scenario, configs, warmup_samples, baseline_samples):
    results = []
    for cfg in configs:
        engine = AlsEvaluator(**cfg)
        first, trigger_count, invalid_count, valid_count = None, 0, 0, 0
        warmup_triggers, bad_samples, early_bad = 0, 0, 0
        for row in rows:
            valid = row["valid_radio"]
            armed = valid_count >= warmup_samples
            result = engine.evaluate({p: row[p] for p in PARAMETERS} if valid else {}, armed=armed)
            valid_count += int(result.valid)
            invalid_count += int(not result.valid)
            if result.first_trigger:
                trigger_count += 1
                warmup_triggers += int(not armed)
                if first is None:
                    first = row["elapsed_s"]
            if result.valid and armed and result.ready and result.decision.switch:
                bad_samples += 1
                early_bad += int(row["sample_index"] < baseline_samples)
            if not valid and result.first_trigger:
                raise AssertionError("Invalid RF tidak boleh memicu")
        assert trigger_count <= 1 and warmup_triggers == 0
        t0 = scenario["injection_t0_s"]
        pre = first is not None and t0 is not None and first < t0
        if first is None:
            timing = "NO_TRIGGER"
        elif t0 is None:
            timing = "CONTROL_ACTIVATION"
        elif pre:
            timing = "BEFORE_INJECTION_LATCHED"
        elif first <= scenario["last_affected_s"]:
            timing = "DURING_INJECTION"
        else:
            timing = "AFTER_INJECTION"
        # Preserve first trigger; do not reset a prior activation to manufacture
        # successful detection of the injected event.
        response = first - t0 if first is not None and t0 is not None and not pre else None
        reference = scenario.get("floor_crossing_reference_s")
        vs_floor = first - reference if first is not None and reference is not None and not pre else None
        if scenario["scenario"] in ("RF_gap_10s", "invalid_255_3", "spike_during_warmup"):
            response = None  # Availability/initialization tests, not RF detection latency.
        results.append({"data_kind": "SYNTHETIC_LOG_DERIVED", "scenario": scenario["scenario"],
            **{k: v for k, v in cfg.items() if k != "floors"}, "warmup_samples": warmup_samples,
            "RF_rows": len(rows), "valid_RF": valid_count, "invalid_RF": invalid_count,
            "first_trigger_s": first, "trigger_count": trigger_count, "timing": timing,
            "injection_t0_s": t0, "injection_response_latency_s": response,
            "floor_crossing_reference_s": reference, "response_vs_floor_reference_s": vs_floor,
            "pre_injection_latched": pre, "armed_BAD_samples": bad_samples,
            "armed_BAD_before_injection_window": early_bad,
            "warmup_trigger_count": warmup_triggers, "final_latched": engine.latched,
            "switching_latency_s": None, "total_latency_s": None})
    return results


def output_path(path, sources):
    out = Path(path).expanduser().resolve()
    protected = Path(__file__).resolve().parent / "data"
    if out == protected or protected in out.parents or out in protected.parents:
        raise ValueError("Output sintetis harus terpisah dari pohon data mentah")
    for source in sources:
        source = Path(source).resolve()
        if out == source or source in out.parents or out in source.parents:
            raise ValueError("Output sintetis tidak boleh berada di dalam/di atas sumber")
    if out.exists():
        raise ValueError("Output sudah ada; gunakan direktori BARU")
    return out


def write_csv(path, rows):
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run(args):
    paths = [Path(p).resolve() for p in args.sessions]
    if len(paths) != len(set(paths)):
        raise ValueError("Sumber sintetis duplikat")
    out = output_path(args.outdir, paths)
    recordings = [load_recording(p) for p in paths]
    floors, floor_manifest = load_floors(args.floors, recordings)
    if floors is None:
        raise ValueError("Uji sintetis memerlukan --floors eksplisit")
    configs = configurations(floors, args.reference_only)
    # Snapshot ALL raw files, not only the replay subset; preserve data and code.
    inputs = {str(p): digest(p) for source in paths for p in sorted(source.iterdir()) if p.is_file()}
    for p in [Path(args.floors).resolve(), Path(__file__).resolve(),
              Path(__file__).with_name("replay.py"), *sorted((Path(__file__).resolve().parents[1] / "src").glob("*.py"))]:
        inputs[str(p)] = digest(p)
    prepared = [build_base(r, floors, args.baseline_samples) for r in recordings]
    # Ramp-to-floor scenarios need a longer tail; the baseline/first 120 tail rows are the
    # same deterministic tiling, so the other scenarios are unaffected.
    extended = []
    for recording, (base, _) in zip(recordings, prepared):
        tail = max(ramp_floor_plan(base, floors, args.baseline_samples, rate)["tail_samples"]
                   for rate in RAMP_TO_FLOOR.values())
        extended.append(build_base(recording, floors, args.baseline_samples, tail_samples=max(120, tail))[0])
    out.mkdir(parents=True, exist_ok=False)
    all_results, manifests = [], []
    for recording, (base, provenance), long_base in zip(recordings, prepared, extended):
        sid = recording["directory"].name
        folder = out / ("SYNTHETIC_" + sid)
        folder.mkdir()
        for name in SCENARIOS:
            rows, meta = make_scenario(long_base if name in RAMP_TO_FLOOR else base, name,
                                       args.baseline_samples, floors)
            meta.update(provenance)
            if name in RAMP_TO_FLOOR:
                meta["tail_samples"] = len(long_base) - args.baseline_samples
            meta["source_input_sha256"] = {p: h for p, h in inputs.items() if str(recording["directory"]) + "/" in p}
            write_csv(folder / (name + ".csv"), rows)
            write_json(folder / (name + ".json"), meta)
            evaluated = evaluate_scenario(rows, meta, configs, provenance["warmup_samples"], args.baseline_samples)
            all_results.extend({"source_session": sid, **r} for r in evaluated)
            manifests.append(meta)
    write_csv(out / "evaluations.csv", all_results)
    aggregates = []
    for name in SCENARIOS:
        for mode, voting in itertools.product(("A", "B", "C"), ("OR", "AND", "MAJORITY")):
            group = [r for r in all_results if (r["scenario"], r["mode"], r["combination"]) == (name, mode, voting)]
            counts = Counter(r["timing"] for r in group)
            latency = [r["injection_response_latency_s"] for r in group if r["injection_response_latency_s"] is not None]
            aggregates.append({"scenario": name, "mode": mode, "voting": voting, "cases": len(group),
                "no_trigger": counts["NO_TRIGGER"], "control_activation": counts["CONTROL_ACTIVATION"],
                "pre_injection_latched": counts["BEFORE_INJECTION_LATCHED"],
                "during_injection": counts["DURING_INJECTION"], "after_injection": counts["AFTER_INJECTION"],
                "response_latency_median_s": statistics.median(latency) if latency else None})
    write_csv(out / "scenario_summary.csv", aggregates)
    unchanged = all(digest(p) == h for p, h in inputs.items())
    write_json(out / "manifest.json", {"data_kind": "SYNTHETIC_LOG_DERIVED", "hardware_output": False,
        "source_sessions": [p.name for p in paths], "source_and_code_hashes": inputs,
        "source_hashes_unchanged": unchanged, "floor_manifest": floor_manifest,
        "configurations_per_scenario": len(configs), "scenarios_per_source": len(SCENARIOS),
        "synthetic_datasets": len(manifests), "evaluation_count": len(all_results),
        "method": "deterministic tiling/lift + known raw perturbations; not fitted or independently validated",
        "independence": "derived from existing recordings; not extra independent field trials",
        "warmup_rule": "half of constructed initial baseline sample count; same across configurations",
        "new_field_data_collection": "closed; physical ALS-LoRa trial later when installed",
        "parameter_selection": "no winner selection or change to locked HF",
        "latency_scope": "logical response to known synthetic injection; no LoRa switching/total latency",
        "scenario_metadata": manifests})
    if not unchanged:
        raise ValueError("Input berubah selama uji; jangan gunakan hasil sebelum ditinjau")
    report = ["# Pengujian sintetis ALS berbasis log — SYNTHETIC_LOG_DERIVED", "",
        f"Sumber: {len(paths)} rekaman; {len(manifests)} dataset turunan; {len(configs)} konfigurasi per dataset; {len(all_results)} evaluasi.",
        "", "## Batas dan metode",
        "- Bukan rekaman lapangan tambahan, validasi independen, atau bukti latency LoRa fisik.",
        "- Tiga validator asli tetap terpisah; hasil turunan tidak menambah jumlah pengulangan lapangan.",
        "- Blok dekat bertanda ditile (sinyal dan interval positif), direbase ke nol, lalu RSSI/REMRSSI diangkat dengan offset tetap agar empat indikator baseline > HF+10. Offset setiap sumber dicatat. Ini kontrol buatan, bukan koreksi data lapangan.",
        f"- Baseline buatan {args.baseline_samples} RF: separuh warm-up, separuh interval kontrol; diikuti 120 RF untuk injeksi/pemulihan. Jumlah ini spesifikasi fixture, bukan durasi minimum lapangan atau jaminan konvergensi.",
        "- Spike ±40 raw; burst 5 sampel; ramp 30 sampel hingga -60; penurunan menetap 60 sampel -60; dua penurunan terpisah recovery; gap 10 detik; sentinel 255; remote nol; spike saat warm-up. SNR selalu dihitung ulang dari raw.",
        "- Kontrol mempertahankan fluktuasi dan sambungan tile sumber; trigger kontrol dilaporkan, tidak disembunyikan atau direset sebelum injeksi.",
        "- HF tetap. A/C memakai 9 set OFAT ×3 voting; B hanya 3 voting: 57 kasus efektif bila bukan --reference-only. Tidak memilih parameter terbaik dari matriks sintetis ini.",
        "- Waktu injeksi diketahui. injection_response_latency_s adalah respons logis terhadap injeksi (termasuk respons rebound), bukan detection latency lapangan; kosong untuk pre-latch, gap/invalid/warm-up dan tidak ada trigger. Kolom fisik kosong, bukan nol.",
        "- Heartbeat tidak disimulasikan; tidak mengarang LOST atau menambah gate heartbeat.",
        "- ramp_to_floor_slow/fast (PG-061): RSSI/REMRSSI turun linear 0,3 / 1,2 raw per sampel (laju deskriptif lapangan Eval 1 / Eval 2) sampai median baseline keempat indikator 15 raw di bawah HF, lalu bertahan 60 sampel. Acuan floor_crossing_reference_s = langkah pertama ketika keempat median nominal <= HF (acuan sintetis, bukan t0 lapangan); response_vs_floor_reference_s = trigger pertama - acuan (negatif = sebelum menyentuh floor).",
        "", "## Ringkasan skenario (semua sumber dan konfigurasi)",
        "| Skenario | Kasus | Tidak trigger | Kontrol trigger | Sudah latch sebelum injeksi | Saat injeksi | Sesudah injeksi |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for name in SCENARIOS:
        group = [r for r in all_results if r["scenario"] == name]
        c = Counter(r["timing"] for r in group)
        report.append(f"| {name} | {len(group)} | {c['NO_TRIGGER']} | {c['CONTROL_ACTIVATION']} | {c['BEFORE_INJECTION_LATCHED']} | {c['DURING_INJECTION']} | {c['AFTER_INJECTION']} |")
    report += ["", "## Pemeriksaan integritas",
        f"{len(inputs)} hash sumber/kode cocok; latch maksimal sekali dan tidak ada trigger saat warm-up/invalid pada seluruh evaluasi.",
        "Ini pemeriksaan invariants software, bukan semua skenario dinyatakan berhasil mendeteksi.",
        "", "Lihat evaluations.csv, scenario_summary.csv dan manifest.json untuk semua hasil, termasuk konfigurasi yang tidak memicu."]
    (out / "REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps({"outdir": str(out), "synthetic_datasets": len(manifests),
        "evaluations": len(all_results), "input_hashes_unchanged": unchanged}, indent=2))
    return 0
