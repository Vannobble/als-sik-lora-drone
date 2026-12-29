"""Serial pasif: pyserial + parser v20 ardupilotmega seperti fix_telem_sniff.py."""

import csv
import json
import os
import signal
import time
from collections import Counter
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

from common import FIELDS, RECORDING_VERSION, SCHEMA_VERSION, UNITS_PER_DB, write_json
from common import radio_values
from heartbeat import HeartbeatMonitor

HEARTBEAT_FIELDS = (
    "epoch", "elapsed_s", "sysid", "compid", "sequence", "type", "autopilot",
    "matched", "accepted", "duplicate", "reason", "interval_s", "age_s", "status",
)


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


class PassiveParser:
    def __init__(self):
        from pymavlink.dialects.v20 import ardupilotmega
        self.parser = ardupilotmega.MAVLink(None)
        self.parser.robust_parsing = True
        self.errors = 0

    def feed(self, raw):
        for byte in raw:
            try:
                msg = self.parser.parse_char(bytes([byte]))
            except Exception:
                self.errors += 1
                continue
            if msg is not None:
                yield msg


class SessionWriter:
    """Menyimpan semua pesan; hanya satu tipe dan satu pengirim jadi sampel RF."""

    def __init__(self, directory, stack, radio_type, source=None,
                 heartbeat_source=(255, 190), heartbeat_timeout=5.0, duplicate_window=0.25,
                 listener=None):
        self.directory = directory
        self.listener = listener  # mis. als_live.AlsLive; menerima heartbeat & RF
        self.radio_type = radio_type
        self.source = source
        self.counts = Counter()
        self.sources = Counter()
        self.bad = self.unknown = self.invalid = self.samples = 0
        self.valid_samples = 0
        self.last_radio = None
        self.last_valid_radio = None
        self.last_values = None
        self.last_invalid_reason = ""
        self.gaps = []
        self.heartbeat = HeartbeatMonitor(heartbeat_source, heartbeat_timeout, duplicate_window)
        self.heartbeat_events = 0
        self.jsonl = stack.enter_context((directory / "mavlink.jsonl").open("w", encoding="utf-8"))
        self.csv_file = stack.enter_context((directory / "samples.csv").open("w", newline="", encoding="utf-8"))
        self.csv = csv.DictWriter(self.csv_file, fieldnames=FIELDS)
        self.csv.writeheader()
        self.csv_file.flush()
        self.hb_file = stack.enter_context((directory / "heartbeat.csv").open("w", newline="", encoding="utf-8"))
        self.hb_csv = csv.DictWriter(self.hb_file, fieldnames=HEARTBEAT_FIELDS)
        self.hb_csv.writeheader()
        self.hb_file.flush()
        self.hb_events_file = stack.enter_context((directory / "heartbeat_events.jsonl").open("w", encoding="utf-8"))

    def _write_heartbeat_events(self, events, epoch):
        for event in events:
            self.heartbeat_events += 1
            record = {"event_id": self.heartbeat_events, "epoch": epoch, **event}
            self.hb_events_file.write(json.dumps(record, allow_nan=False) + "\n")
            self.hb_events_file.flush()
            os.fsync(self.hb_events_file.fileno())
            if self.listener is not None:
                self.listener.on_heartbeat(event)
            source = event["source"]
            detail = ""
            if event["event"] == "HEARTBEAT_LOST":
                detail = (f" batas t={event['effective_elapsed_s']:.3f}s; "
                          f"teramati terlambat {event['observed_delay_s']:.3f}s")
            elif event["event"] == "HEARTBEAT_RECOVERED":
                detail = f" jeda={event['heartbeat_gap_s']:.3f}s"
            print(f"[{event['event']}] GCS={source[0]}:{source[1]} "
                  f"t={event['elapsed_s']:.3f}s{detail}", flush=True)

    def poll(self, elapsed, epoch):
        self._write_heartbeat_events(self.heartbeat.advance(elapsed), epoch)

    def flush(self, sync=False):
        for stream in (self.jsonl, self.csv_file, self.hb_file, self.hb_events_file):
            stream.flush()
            if sync:
                os.fsync(stream.fileno())

    def accept(self, msg, epoch, elapsed):
        kind = msg.get_type()
        if kind == "BAD_DATA":
            self.bad += 1
            return
        if kind.startswith("UNKNOWN"):
            self.unknown += 1
            return
        source = (msg.get_srcSystem(), msg.get_srcComponent())
        self.counts[kind] += 1
        self.sources[f"{source[0]}:{source[1]}:{kind}"] += 1
        data = msg.to_dict()
        sequence = msg.get_seq()
        record = {"t": epoch, "elapsed_s": elapsed, "type": kind, "sysid": source[0],
                  "compid": source[1], "sequence": sequence, "data": data}
        if kind == "HEARTBEAT":
            info = self.heartbeat.observe(source, sequence, data, elapsed)
            self._write_heartbeat_events(info["events"], epoch)
            state = self.heartbeat.snapshot(elapsed)
            record["heartbeat"] = {key: value for key, value in info.items() if key != "events"}
            self.hb_csv.writerow({"epoch": epoch, "elapsed_s": elapsed,
                                 "sysid": source[0], "compid": source[1], "sequence": sequence,
                                 "type": data.get("type"), "autopilot": data.get("autopilot"),
                                 **record["heartbeat"], "age_s": state["age_s"], "status": state["status"]})
            self.hb_file.flush()
        self.jsonl.write(json.dumps(record, default=str) + "\n")
        if kind != self.radio_type:
            return
        if self.source is None:
            self.source = source
            print(f"[Sumber RF terkunci] sysid={source[0]} compid={source[1]}", flush=True)
        if source != self.source:
            return
        invalid_reason = ""
        try:
            values = radio_values(data)
        except (ValueError, KeyError, TypeError) as exc:
            self.invalid += 1
            invalid_reason = str(exc)
            values = {key: data.get(key) for key in ("rssi", "remrssi", "noise", "remnoise")}
            # Turunan dikosongkan pada CSV; raw asli tetap tersimpan di CSV/JSONL/serial.bin.
            values.update(dict.fromkeys(("snr_local", "snr_remote", "snr_local_est_db", "snr_remote_est_db")))
        else:
            self.valid_samples += 1
            self.last_valid_radio = elapsed
        gap = elapsed - self.last_radio if self.last_radio is not None else None
        if gap is not None:
            self.gaps.append(gap)
        self.last_radio = elapsed
        self.last_values = values
        self.last_invalid_reason = invalid_reason
        row = {"epoch": epoch, "elapsed_s": elapsed, "sysid": source[0], "compid": source[1],
               "message_type": kind, "sequence": sequence, **values,
               "rxerrors": data["rxerrors"], "fixed": data["fixed"], "txbuf": data["txbuf"],
               "radio_gap_s": gap, "valid_radio": int(not invalid_reason),
               "invalid_reason": invalid_reason}
        self.csv.writerow(row)
        self.csv_file.flush()
        self.samples += 1
        if self.listener is not None:
            self.listener.on_radio(elapsed, None if invalid_reason else values, data)

    def summary(self, elapsed, parser_errors=0):
        age = elapsed - self.last_radio if self.last_radio is not None else None
        return {"elapsed_s": elapsed, "radio_type": self.radio_type,
                "selected_source": self.source, "samples": self.samples,
                "valid_radio_samples": self.valid_samples,
                "messages": dict(self.counts), "sources": dict(self.sources),
                "bad_data": self.bad, "unknown": self.unknown, "invalid_radio": self.invalid,
                "parser_errors": parser_errors, "last_radio_age_s": age,
                "last_values": self.last_values,
                "last_invalid_reason": self.last_invalid_reason,
                "last_valid_radio_age_s": elapsed - self.last_valid_radio if self.last_valid_radio is not None else None,
                "heartbeat": self.heartbeat.snapshot(elapsed),
                "max_radio_gap_s": max(self.gaps, default=None)}


def run(args):
    import serial
    from common import stats

    parser = PassiveParser()
    als_kwargs = als_manifest = hardware = None
    lora_mode = getattr(args, "lora", "off") or "off"
    lora_cal = getattr(args, "lora_cal", None)
    if lora_cal is None:  # K3: bawaan 20 paket kalibrasi untuk Uji 2 (trigger), 0 untuk beacon
        lora_cal = 20 if lora_mode == "trigger" else 0
    als_name = getattr(args, "als_config", None) or ("C-AND" if lora_mode != "off" else None)
    if als_name:
        from als_live import load_locked_config
        als_kwargs, als_manifest = load_locked_config(args.als_params, als_name, args.config_id)
    # Buka serial sebelum membuat sesi: kesalahan port tidak menghasilkan sesi kosong.
    # exclusive=True mencegah dua recorder mengambil byte dari port yang sama (Linux).
    with serial.Serial(args.port, args.baud, timeout=0.1, exclusive=True) as ser:
        if lora_mode != "off":
            # Radio LoRa diperiksa sebelum sesi dibuat: gagal wiring tidak menghasilkan sesi kosong.
            from als_live import LoRaHardware
            hardware = LoRaHardware(power_dbm=args.lora_power)
        root = Path(args.outdir).resolve()
        root.mkdir(parents=True, exist_ok=True)
        directory = root / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        directory.mkdir()
        start_mono = time.monotonic()
        metadata = {
            "schema_version": SCHEMA_VERSION, "recording_version": RECORDING_VERSION,
            "session": directory.name,
            "started_at": datetime.now().astimezone().isoformat(), "start_epoch": time.time(),
            "start_monotonic": start_mono, "boot_id": boot_id(), "day": args.day,
            "run": args.run, "config_id": args.config_id, "site": args.site,
            "operator": args.operator, "weather": args.weather, "equipment_notes": args.equipment_notes,
            "hardware": {"flight_controller": "Pixhawk Cube Orange", "radio": "SiK 433 MHz",
                         "companion": args.companion_model,
                         "fallback": ("Dragino LoRa Shield (tidak diaktifkan oleh recorder)" if hardware is None
                                      else "Dragino LoRa Shield via SPI Pi (diaktifkan recorder)")},
            "als_live": als_manifest,
            "lora": None if hardware is None else {"mode": lora_mode, "trial": args.lora_trial,
                                                    "interval_s": args.lora_interval,
                                                    "cal_count": lora_cal, **hardware.describe()},
            "port": args.port, "baud": args.baud, "radio_type": args.radio_type,
            "units": {"rssi": "raw", "remrssi": "raw", "snr_local": "raw_difference",
                      "snr_remote": "raw_difference", "snr_est_db_divisor": UNITS_PER_DB},
            "local_side": args.local_side, "note": args.note,
            "heartbeat_monitor": {"source": args.heartbeat_source, "type": 6, "autopilot": 8,
                                  "timeout_s": args.heartbeat_timeout,
                                  "duplicate_window_s": args.heartbeat_duplicate_window,
                                  "role": "acuan GCS menuju sisi sniff; bukan pemicu switching",
                                  "path_verification": "arah/jalur RF dicatat operator pada equipment_notes atau mark"},
            "validity": "255 = invalid/unknown; raw tetap disimpan, SNR turunan kosong, tidak dipakai fitting",
            "timing": "elapsed_s memakai monotonic pada pemrosesan serial, bukan waktu internal radio",
        }
        write_json(directory / "metadata.json", metadata)
        (directory / "events.jsonl").touch()
        running = True

        def stop(signum, frame):
            nonlocal running
            running = False

        old_handlers = {s: signal.signal(s, stop) for s in (signal.SIGINT, signal.SIGTERM)}
        print(f"\nSESI: {directory}\nBuka terminal kedua untuk perintah mark. Ctrl+C untuk selesai.", flush=True)
        print("Mark mudah di terminal kedua: python3 field_test.py mark (sesi aktif dipilih otomatis).", flush=True)
        print("Akuisisi pasif; seluruh RADIO_STATUS diterima pada laju aslinya.", flush=True)
        print(f"Heartbeat GCS={args.heartbeat_source or 'auto tipe GCS pertama'}; "
              f"timeout={args.heartbeat_timeout:g}s. Mark tetap melalui terminal kedua.", flush=True)
        error = None
        writer = None
        als = None
        try:
            with ExitStack() as stack:
                raw_file = stack.enter_context((directory / "serial.bin").open("wb"))
                if als_kwargs is not None:
                    from als_live import AlsLive, LoRaBeacon

                    def session_elapsed():
                        return time.monotonic() - start_mono

                    beacon = None
                    if hardware is not None:
                        beacon = LoRaBeacon(hardware.send, lora_mode, args.lora_trial,
                                            args.lora_interval, session_elapsed, lambda row: als.on_tx(row),
                                            recover=hardware.recover,
                                            on_recovery=lambda info: als.on_recovery(info))
                    als = AlsLive(directory, als_kwargs, als_manifest, session_elapsed, beacon,
                                  cal_count=lora_cal)
                    print(f"ALS live {als_name} aktif; LoRa={lora_mode}"
                          + (f" trial={args.lora_trial} interval={args.lora_interval:g}s" if beacon else ""),
                          flush=True)
                writer = SessionWriter(directory, stack, args.radio_type, args.source,
                                       args.heartbeat_source, args.heartbeat_timeout,
                                       args.heartbeat_duplicate_window, listener=als)
                if als is not None and als.lora is not None:
                    als.lora.start()
                last_status = last_flush = last_marks = start_mono
                last_event_count = 0
                while running:
                    raw = ser.read(256)
                    raw_file.write(raw)
                    writer.poll(time.monotonic() - start_mono, time.time())
                    for msg in parser.feed(raw):
                        writer.accept(msg, time.time(), time.monotonic() - start_mono)
                    now = time.monotonic()
                    elapsed = now - start_mono
                    writer.poll(elapsed, time.time())
                    if als is not None and now - last_marks >= 0.2:
                        als.poll_marks()
                        last_marks = now
                    if now - last_flush >= 1:
                        raw_file.flush()
                        writer.flush()
                        last_flush = now
                    if (now - last_status >= args.status_interval
                            or writer.heartbeat_events != last_event_count):
                        summary = writer.summary(elapsed, parser.errors)
                        write_json(directory / "live.json", summary)
                        age = summary["last_radio_age_s"]
                        age_text = "belum ada" if age is None else f"{age:.1f}s"
                        flag = " [DATA RADIO TIDAK SEGAR]" if age is None or age >= args.stale_seconds else ""
                        hb = summary["heartbeat"]
                        hb_age = "belum ada" if hb["age_s"] is None else f"{hb['age_s']:.1f}s"
                        print(f"t={elapsed:.1f}s RF={writer.samples} valid={writer.valid_samples} "
                              f"invalid={writer.invalid} BAD_DATA={writer.bad} "
                              f"umur_radio={age_text}{flag}", flush=True)
                        print(f"  HB GCS={hb['source'] or 'auto'} {hb['status']} umur={hb_age} "
                              f"diterima={hb['accepted_messages']} duplikat={hb['duplicate_messages']} "
                              f"diabaikan={hb['ignored_messages']} LOST={hb['loss_episodes']} "
                              f"pulih={hb['recoveries']}", flush=True)
                        if writer.last_values is not None and not writer.last_invalid_reason:
                            v = writer.last_values
                            print(f"  Terakhir: RSSI={v['rssi']:g} REMRSSI={v['remrssi']:g} "
                                  f"SNR={v['snr_local']:g} REMSNR={v['snr_remote']:g} (raw/selisih raw)",
                                  flush=True)
                        elif writer.last_invalid_reason:
                            print(f"  RF terakhir INVALID: {writer.last_invalid_reason}", flush=True)
                        if als is not None:
                            print(als.status_line(), flush=True)
                        last_status = now
                        last_event_count = writer.heartbeat_events
                    if args.duration is not None and elapsed >= args.duration:
                        break
                # Flush eksplisit sebelum menutup sesi; tidak mengirim apa pun ke serial.
                writer.poll(time.monotonic() - start_mono, time.time())
                writer.flush(sync=True)
                raw_file.flush()
                os.fsync(raw_file.fileno())
        except (OSError, serial.SerialException) as exc:
            error = str(exc)
        finally:
            if als is not None:
                if als.cal_count and als.lora is not None:
                    print(f"Kalibrasi jam LoRa: {als.cal_count} paket (±{als.cal_count * args.lora_interval:.0f} s). "
                          "Tetap di 0 m, logger laptop tetap jalan, jangan cabut daya.", flush=True)
                als.close()
                if als.cal_count and als.lora is not None:
                    print(f"Kalibrasi selesai: {als.cal_sent}/{als.cal_count} paket. "
                          "Sekarang logger laptop boleh dihentikan.", flush=True)
            if hardware is not None:
                hardware.close()
            elapsed = time.monotonic() - start_mono
            summary = writer.summary(elapsed, parser.errors) if writer else {"elapsed_s": elapsed}
            if als is not None:
                summary["als_live"] = {"config": als_name, "trigger": als.live.trigger,
                                       "trigger_cause": als.live.trigger_cause,
                                       "move_elapsed_s": als.live.move_at, "base_elapsed_s": als.live.base,
                                       "warmup_n": als.live.warmup_n,
                                       "lora_sent": als.lora.sent if als.lora else None,
                                       "lora_cal_sent": als.cal_sent,
                                       "lora_error": als.lora.error if als.lora else None}
            summary.update({"ended_at": datetime.now().astimezone().isoformat(), "error": error,
                            "radio_gap_stats_s": stats(writer.gaps) if writer else {"n": 0}})
            write_json(directory / "summary.json", summary)
            for sig, handler in old_handlers.items():
                signal.signal(sig, handler)
            print(f"Selesai: {directory}\nSampel={summary.get('samples', 0)}; error={error}", flush=True)
        return 1 if error else 0
