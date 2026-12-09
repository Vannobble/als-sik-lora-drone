"""Penandaan lewat terminal kedua; tidak membuka serial atau mengirim MAVLink."""

import fcntl
import json
import math
import os
import time
from datetime import datetime
from pathlib import Path
from argparse import Namespace

from common import read_events, read_json


def write_mark(args):
    directory = Path(args.session).resolve()
    meta = read_json(directory / "metadata.json")
    summary_path = directory / "summary.json"
    if args.at is None:
        if summary_path.exists():
            raise ValueError("Sesi sudah selesai. Gunakan --at DETIK untuk anotasi retrospektif.")
        from record import boot_id
        if boot_id() != meta["boot_id"]:
            raise ValueError("Raspberry Pi sudah reboot. Gunakan --at berdasarkan elapsed_s rekaman.")
        elapsed = time.monotonic() - meta["start_monotonic"]
    else:
        elapsed = args.at
        if summary_path.exists() and elapsed > read_json(summary_path)["elapsed_s"]:
            raise ValueError("--at berada di luar durasi sesi")
    if not math.isfinite(elapsed) or elapsed < 0:
        raise ValueError("Waktu anotasi harus finite dan >= 0")
    path = directory / "events.jsonl"
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        previous = [e for e in read_events(path) if e["elapsed_s"] <= elapsed]
        last = previous[-1] if previous else {}
        distance = args.distance if args.distance is not None else last.get("distance_m")
        if distance is None:
            raise ValueError("Anotasi pertama memerlukan --distance METER")
        # Jarak baru tidak mewarisi label lama secara diam-diam.
        changed = distance != last.get("distance_m")
        state = args.state or ("unknown" if changed else last.get("state", "unknown"))
        event = {"elapsed_s": elapsed, "distance_m": distance,
                 "state": state, "phase": args.phase or last.get("phase", "hold"),
                 "note": args.note, "created_at": datetime.now().astimezone().isoformat(),
                 "retrospective": args.at is not None}
        if state in ("usable", "critical", "lost") and not args.note:
            raise ValueError("Label usable/critical/lost memerlukan --note bukti pengamatan GCS")
        stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    return event


def ask_distance(default=None):
    while True:
        suffix = f" [{default:g}]" if default is not None else ""
        text = input(f"Jarak aktual (meter){suffix}: ").strip().replace(",", ".")
        if not text and default is not None:
            return default
        try:
            number = float(text)
            if not math.isfinite(number) or number < 0:
                raise ValueError()
            return number
        except ValueError:
            print("Isi angka jarak >= 0, misalnya 100 atau 12,5.")


def ask_note(default=None):
    while True:
        text = input("Catatan" + (f" [Enter: {default}]" if default else " pengamatan GCS/kejadian (wajib)") + ": ").strip()
        if text or default:
            return text or default
        print("Isi kejadian yang benar-benar diamati.")


def ask_state(point=False):
    options = {"1": "unknown", "2": "usable"}
    print("Kondisi: 1 Belum dinilai/unknown [default] | 2 Telemetri GCS normal/usable")
    if not point:
        options.update({"3": "lost", "4": "recovery", "5": "critical"})
        print("         3 Hilang/lost | 4 Pemulihan/recovery | 5 Zona praputus terkonfirmasi/critical")
    while True:
        value = input("Pilih kondisi: ").strip() or "1"
        if value in options:
            if value == "5":
                print("Critical untuk zona praputus yang dikonfirmasi lintasan/pengulangan, bukan RSSI rendah saja.")
            return options[value]
        print("Pilih nomor kondisi yang tersedia.")


def interactive(directory):
    from sessions import is_active
    if not is_active(directory):
        raise ValueError("Sesi tidak sedang direkam. Untuk koreksi sesi selesai: "
                         "mark ID_SESI --at DETIK --distance METER --note CATATAN")
    print(f"\nMENU MARK — sesi {directory.name}\n{directory}")
    print("LOST/pemulihan heartbeat dicatat otomatis. Normal berarti telemetri GCS, bukan Wi-Fi/SSH.")
    try:
        while True:
            if not is_active(directory):
                print("Perekaman selesai atau status tidak lagi segar. Menu mark ditutup.")
                return 0
            events = read_events(directory / "events.jsonl")
            last = events[-1] if events else {}
            distance = last.get("distance_m")
            print("\nTerakhir: " + (f"{distance:g} m | {last['phase']} | {last['state']}" if last else "belum ada mark"))
            live = directory / "live.json"
            if live.exists():
                snapshot = read_json(live)
                hb = snapshot.get("heartbeat", {})
                age = hb.get("age_s")
                age_text = "belum ada" if age is None else f"{age:.1f}s"
                print(f"Heartbeat GCS (snapshot recorder): {hb.get('status', 'N/A')} | umur {age_text}")
            print("1. Mulai bergerak\n2. Menetap di titik pengukuran\n3. Catat kondisi komunikasi\n4. Catatan kejadian khusus\n0. Keluar menu (recorder tetap berjalan)")
            choice = input("Pilih: ").strip()
            if choice == "0":
                return 0
            if choice not in ("1", "2", "3", "4"):
                print("Pilih 0–4.")
                continue
            if choice == "2" or distance is None:
                distance = ask_distance(distance)
            phase = last.get("phase", "hold")
            if choice == "1":
                state, phase = "unknown", "move"
                note = ask_note(f"Mulai bergerak dari titik {distance:g} m")
            elif choice == "2":
                phase, state = "hold", ask_state(point=True)
                note = ask_note(f"Menetap {distance:g} m; kondisi belum dinilai" if state == "unknown" else None)
            elif choice == "3":
                state = ask_state()
                note = ask_note()
            else:
                state = "unknown"
                note = ask_note()
            # Sesi dipin saat menu dibuka; tidak beralih diam-diam ke recorder baru.
            if not is_active(directory):
                print("Sesi berhenti saat pengisian; mark belum disimpan. Gunakan --at untuk koreksi.")
                return 0
            event = write_mark(Namespace(session=str(directory), at=None, distance=distance,
                                        state=state, phase=phase, note=note))
            print(f"✓ Tersimpan t={event['elapsed_s']:.1f}s | {distance:g} m | {phase} | {state}")
    except (EOFError, KeyboardInterrupt):
        print("\nMenu mark ditutup; recorder di terminal pertama tetap berjalan.")
        return 0


def run(args):
    from sessions import resolve_session
    directory = resolve_session(args.session)
    if getattr(args, "interactive", False):
        return interactive(directory)
    args.session = str(directory)
    event = write_mark(args)
    print(json.dumps(event, indent=2, ensure_ascii=False))
    return 0
