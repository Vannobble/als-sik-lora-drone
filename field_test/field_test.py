#!/usr/bin/env python3
"""CLI karakterisasi Hard Floor SiK 433 MHz. Lihat README.md sebelum ke lapangan."""

import argparse
import math
import json
import sys
from datetime import date
from pathlib import Path

from common import STATES


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("Harus angka finite > 0")
    return number


def nonnegative(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("Harus angka finite >= 0")
    return number


def positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("Harus integer > 0")
    return number


def source_id(value):
    try:
        parts = tuple(int(v) for v in value.split(":"))
        if len(parts) != 2 or any(not 0 <= n <= 255 for n in parts):
            raise ValueError()
        return parts
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Gunakan SYSID:COMPID, masing-masing 0..255") from exc


def iso_date(value):
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Gunakan tanggal YYYY-MM-DD") from exc


def heartbeat_source(value):
    return None if value.lower() == "auto" else source_id(value)


def saved_record_args():
    """Bangun argumen dari konfigurasi; validasi nilai tetap melalui argparse."""
    directory = Path(__file__).resolve().parent
    settings = json.loads((directory / "settings.json").read_text(encoding="utf-8"))
    allowed = {"port", "baud", "outdir", "day", "run", "config_id", "site", "operator",
               "weather", "equipment_notes", "local_side", "note", "source", "radio_type",
               "duration", "status_interval", "stale_seconds", "heartbeat_source",
               "heartbeat_timeout", "heartbeat_duplicate_window", "companion_model",
               "als_config", "als_params", "lora", "lora_trial", "lora_interval", "lora_power"}
    if not isinstance(settings, dict):
        raise ValueError("settings.json harus berupa object JSON")
    unknown = set(settings) - allowed
    if unknown:
        raise ValueError(f"Pengaturan tidak dikenal: {', '.join(sorted(unknown))}")
    arguments = []
    for key, value in settings.items():
        if value is None:
            continue
        if isinstance(value, (dict, list, bool)):
            raise ValueError(f"Nilai settings.{key} harus teks/angka/null")
        if key == "outdir":
            path = Path(str(value)).expanduser()
            value = str(path if path.is_absolute() else directory / path)
        # Bentuk --key=value juga mendukung catatan yang dimulai tanda '-'.
        arguments.append(f"--{key.replace('_', '-')}={value}")
    return arguments


# Pintasan lapangan: uji1 = jangkauan (beacon sejak awal), uji2 = switching (diam sampai trigger).
UJI_SHORTCUTS = {"uji1": ("beacon", 100), "uji2": ("trigger", 200)}


def saved_outdir():
    directory = Path(__file__).resolve().parent
    settings = json.loads((directory / "settings.json").read_text(encoding="utf-8"))
    path = Path(str(settings.get("outdir") or "data")).expanduser()
    return path if path.is_absolute() else directory / path


def next_lora_trial(outdir, base):
    """Trial berikutnya dalam blok base+1..base+99 dari metadata sesi yang ada."""
    used = []
    for meta in Path(outdir).glob("*/metadata.json"):
        try:
            trial = (json.loads(meta.read_text(encoding="utf-8")).get("lora") or {}).get("trial")
        except ValueError:
            continue
        if isinstance(trial, int) and base < trial < base + 100:
            used.append(trial)
    trial = max(used, default=base) + 1
    if trial >= base + 100:
        raise ValueError(f"Trial blok {base} penuh; pakai --lora-trial")
    return trial


def main(argv=None):
    parser = argparse.ArgumentParser(description="Karakterisasi Hard Floor SiK 433 MHz (sniff pasif)")
    sub = parser.add_subparsers(dest="command", required=True)
    record = sub.add_parser("record", help="Rekam byte serial, semua MAVLink, dan sampel RF")
    record.add_argument("--port", default="/dev/serial0")
    record.add_argument("--baud", type=positive_int, default=57600)
    record.add_argument("--outdir", default=str(Path(__file__).resolve().parent / "data"))
    record.add_argument("--day", type=iso_date, default=date.today().isoformat())
    record.add_argument("--run", type=positive_int, default=1)
    record.add_argument("--config-id", required=True, help="ID konfigurasi fisik, mis. sik433-v1")
    record.add_argument("--site", default="Gedung F FILKOM UB")
    record.add_argument("--operator", default="")
    record.add_argument("--weather", default="")
    record.add_argument("--equipment-notes", default="", help="Firmware, power, air rate, antena, tinggi, orientasi")
    record.add_argument("--local-side", choices=("unknown", "uav", "gcs"), default="unknown",
                        help="Sisi radio pelapor, hanya isi jika telah diverifikasi")
    record.add_argument("--note", default="")
    record.add_argument("--source", type=source_id, help="Kunci pengirim SYSID:COMPID; default pengirim radio pertama")
    record.add_argument("--radio-type", choices=("RADIO_STATUS", "RADIO"), default="RADIO_STATUS")
    record.add_argument("--duration", type=positive, help="Durasi maksimum, detik; default sampai Ctrl+C")
    record.add_argument("--status-interval", type=positive, default=1.0)
    record.add_argument("--stale-seconds", type=positive, default=3.0)
    record.add_argument("--heartbeat-source", type=heartbeat_source, default=(255, 190),
                        help="GCS SYSID:COMPID atau auto; selalu memeriksa tipe GCS")
    record.add_argument("--heartbeat-timeout", type=positive, default=5.0)
    record.add_argument("--heartbeat-duplicate-window", type=nonnegative, default=0.25)
    record.add_argument("--companion-model", default="Raspberry Pi 4B")
    record.add_argument("--als-config", help="Jalankan ALS live, mis. C-AND (default C-AND bila --lora aktif)")
    record.add_argument("--als-params", default=str(Path(__file__).resolve().parent / "parameter_als_v2.json"),
                        help="Parameter terkunci (PARAM-OPS-001)")
    record.add_argument("--lora", choices=("off", "beacon", "trigger"), default="off",
                        help="beacon: memancar sejak awal (Uji 1); trigger: diam sampai ALS memicu (Uji 2)")
    record.add_argument("--lora-trial", type=positive_int, help="ID trial di paket LoRa (wajib bila --lora aktif)")
    record.add_argument("--lora-interval", type=positive, default=1.0, help="Detik antar paket LoRa")
    record.add_argument("--lora-cal", type=int, default=None, metavar="N",
                        help="Paket kalibrasi jam (flag 0x08) saat recorder ditutup di 0 m; "
                             "bawaan 20 untuk trigger, 0 untuk beacon (K3)")
    record.add_argument("--lora-power", type=int, choices=range(2, 21), default=20, metavar="2..20",
                        help="Daya TX PA_BOOST dBm")
    record.add_argument("--confirm-tx", action="store_true",
                        help="Wajib bila --lora aktif: antena 390 MHz terpasang dan izin memancar")

    mark = sub.add_parser("mark", help="Anotasi sesi dari terminal kedua")
    mark.add_argument("session", nargs="?", help="ID/path sesi, active (default), atau latest")
    mark.add_argument("--distance", type=nonnegative)
    mark.add_argument("--state", choices=STATES)
    mark.add_argument("--phase", choices=("hold", "move"))
    mark.add_argument("--note", help="Catatan; tanpa opsi mark membuka menu interaktif")
    mark.add_argument("--at", type=nonnegative, help="Waktu efektif elapsed_s untuk anotasi retrospektif")

    sessions = sub.add_parser("sessions", help="Daftar ID sesi dan status perekaman")
    sessions.add_argument("--limit", type=positive_int, default=10)

    replay = sub.add_parser("replay", help="Evaluasi ALS offline dari rekaman, tanpa serial/GPIO/LoRa")
    replay.add_argument("sessions", nargs="+", help="ID/path sesi atau latest")
    replay.add_argument("--outdir", required=True, help="Direktori hasil baru")
    replay.add_argument("--modes", nargs="+", choices=("A", "B", "C"), default=["A"])
    replay.add_argument("--combinations", nargs="+", choices=("OR", "AND", "MAJORITY"), default=["OR"])
    replay.add_argument("--alpha", type=positive, default=0.125)
    replay.add_argument("--beta", type=positive, default=0.25)
    replay.add_argument("--u", type=nonnegative, default=4.0)
    replay.add_argument("--baseline-seconds", type=nonnegative, default=120.0)
    replay.add_argument("--floors", help="JSON kandidat floor dengan satuan dan config_id, wajib untuk mode B/C")
    replay.add_argument("--sweep", action="store_true", help="Sweep OFAT alpha/beta/u; ringkasan tanpa trace besar")
    replay.add_argument("--realtime", action="store_true", help="Ikuti jeda waktu asli, termasuk gap tanpa RF")
    replay.add_argument("--speed", type=positive, default=1.0, help="Skala waktu --realtime; 1 = waktu asli")

    synthetic = sub.add_parser("synthetic", help="Uji sintetis turunan log: spike/gap/degradasi, tanpa hardware")
    synthetic.add_argument("sessions", nargs="+", help="ID/path sumber; raw tidak diubah")
    synthetic.add_argument("--outdir", required=True, help="Direktori BARU di luar data mentah")
    synthetic.add_argument("--floors", required=True, help="JSON floor tetap dengan satuan/config_id")
    synthetic.add_argument("--baseline-samples", type=positive_int, default=360,
                           help="Jumlah genap RF baseline BUATAN; separuh warm-up, bukan aturan durasi lapangan")
    synthetic.add_argument("--reference-only", action="store_true", help="9 konfigurasi referensi, default 57 OFAT efektif")

    analysis = sub.add_parser("analyze", help="Ringkasan titik dan kandidat floor dari label critical")
    analysis.add_argument("sessions", nargs="+", help="Direktori sesi pembentukan kandidat/training")
    analysis.add_argument("--validation", nargs="*", default=[], help="Sesi hari berbeda, tidak dipakai fitting")
    analysis.add_argument("--outdir", required=True, help="Direktori hasil BARU")
    analysis.add_argument("--critical-percentile", type=nonnegative, default=95.0)
    analysis.add_argument("--min-samples", type=positive_int, default=30)
    analysis.add_argument("--settle-seconds", type=nonnegative, default=3.0)
    analysis.add_argument("--plot", action="store_true", help="Grafik PNG, membutuhkan matplotlib")

    inspect = sub.add_parser("inspect", help="Statistik log JSONL lama, tanpa menyimpulkan floor")
    inspect.add_argument("jsonl")
    inspect.add_argument("--radio-type", choices=("RADIO_STATUS", "RADIO"), default="RADIO_STATUS")
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ["record"]
    if argv[0] in UJI_SHORTCUTS:
        mode, base = UJI_SHORTCUTS[argv[0]]
        try:
            trial = next_lora_trial(saved_outdir(), base)
        except (OSError, ValueError) as exc:
            parser.error(f"Tidak dapat membaca settings.json: {exc}")
        print(f"{argv[0]}: LoRa {mode}, trial {trial} (antena 390 MHz harus terpasang)", flush=True)
        argv = ["record", "--lora", mode, "--confirm-tx", "--lora-trial", str(trial), *argv[1:]]
    if argv[0] == "record":
        try:
            argv = ["record", *saved_record_args(), *argv[1:]]
        except (OSError, ValueError) as exc:
            parser.error(f"Tidak dapat membaca settings.json: {exc}")
    args = parser.parse_args(argv)
    if args.command == "mark":
        args.interactive = all(getattr(args, key) is None for key in ("distance", "state", "phase", "note", "at"))
        if not args.interactive and not args.note:
            parser.error("Mark langsung memerlukan --note. Untuk menu mudah: python3 field_test.py mark")
    if (args.command == "record"
            and args.heartbeat_duplicate_window >= args.heartbeat_timeout):
        parser.error("Jendela duplikasi heartbeat harus lebih pendek dari timeout")
    if args.command == "record" and args.lora != "off":
        if not args.confirm_tx:
            parser.error("--lora memancar; tambahkan --confirm-tx (antena 390 MHz terpasang)")
        if args.lora_trial is None:
            parser.error("--lora memerlukan --lora-trial N")
        if args.lora_cal is not None and not 0 <= args.lora_cal <= 200:
            parser.error("--lora-cal harus 0..200")
        from lora_sx127x import LoRaConfig, PACKET_LEN, airtime_ms
        toa = airtime_ms(PACKET_LEN, LoRaConfig(tx_power_dbm=args.lora_power))
        if args.lora_interval * 1000 < toa:
            parser.error(f"--lora-interval {args.lora_interval:g}s < time-on-air {toa:.0f} ms")
    if args.command == "analyze" and args.critical_percentile > 100:
        parser.error("--critical-percentile harus 0..100")
    try:
        if args.command == "record":
            from record import run
        elif args.command == "mark":
            from mark import run
        elif args.command in ("analyze", "replay", "synthetic"):
            from sessions import resolve_session
            args.sessions = [str(resolve_session(p)) for p in args.sessions]
            if args.command == "analyze":
                args.validation = [str(resolve_session(p)) for p in args.validation]
                from analyze import run
            elif args.command == "replay":
                from replay import run
            else:
                from synthetic import run
        elif args.command == "sessions":
            from sessions import run
        else:
            from analyze import inspect as run
        return run(args)
    except (OSError, ValueError, KeyError, ImportError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
