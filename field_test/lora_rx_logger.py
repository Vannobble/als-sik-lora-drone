#!/usr/bin/env python3
"""Logger penerima LoRa darat di laptop (A5, PG-083).

Membaca keluaran Serial `lora_rx_gnd.ino` (Uno + Dragino) dan menulis setiap baris
apa adanya ke CSV bersama waktu terima laptop. Berkas ini sengaja berdiri sendiri
(hanya butuh Python 3.8+ dan pyserial) agar cukup disalin ke laptop GCS.

Kolom keluaran:
    host_wall_epoch  time.time() laptop saat baris lengkap diterima (jam yang sama
                     dengan tlog Mission Planner di laptop itu)
    host_wall_utc    bentuk ISO dari host_wall_epoch
    host_mono_s      time.perf_counter() (resolusi tinggi, tidak loncat bila jam diubah)
    kind             kolom pertama baris Uno: BOOT/RX/RXERR/STAT/ERR/# (komentar)
    raw              baris asli tanpa diubah

Data mentah tidak ditafsirkan di sini; pencocokan paket dan sinkron jam dikerjakan
`field_test/lora_sync.py` di Pi. Membuka port Serial me-reset Uno (DTR), jadi
jalankan logger SEBELUM Pi mulai memancar dan pastikan baris BOOT muncul.

Contoh:
    py lora_rx_logger.py --list
    py lora_rx_logger.py --port COM5
    python3 lora_rx_logger.py --port /dev/ttyACM0 --out rx_uji1.csv
Hentikan dengan Ctrl+C. Satu berkas per sesi; berkas lama tidak ditimpa.
"""
import argparse
import csv
import os
import sys
import time
from datetime import datetime, timezone

FIELDS = ("host_wall_epoch", "host_wall_utc", "host_mono_s", "kind", "raw")
KINDS = ("BOOT", "RX", "RXERR", "STAT", "ERR")


def line_kind(raw):
    if raw.startswith("#"):
        return "#"
    head = raw.split(",", 1)[0]
    return head if head in KINDS else "OTHER"


def make_row(raw, wall=None, mono=None):
    wall = time.time() if wall is None else wall
    mono = time.perf_counter() if mono is None else mono
    utc = datetime.fromtimestamp(wall, timezone.utc).isoformat(timespec="milliseconds")
    return {"host_wall_epoch": "%.6f" % wall, "host_wall_utc": utc,
            "host_mono_s": "%.6f" % mono, "kind": line_kind(raw), "raw": raw}


def default_out():
    return "lora_rx_%s.csv" % datetime.now().strftime("%Y%m%d_%H%M%S")


def run(lines, out_path, echo=print, stop_after=None):
    """lines: iterable bytes/str per baris. Mengembalikan jumlah per jenis."""
    counts = {}
    # mode "x": tidak pernah menimpa log penerimaan yang sudah ada
    with open(out_path, "x", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        fh.flush()
        for item in lines:
            wall, mono = time.time(), time.perf_counter()  # secepat mungkin sesudah baris lengkap
            raw = item.decode("ascii", "replace") if isinstance(item, bytes) else item
            raw = raw.rstrip("\r\n")
            if not raw:
                continue
            row = make_row(raw, wall, mono)
            w.writerow(row)
            fh.flush()
            counts[row["kind"]] = counts.get(row["kind"], 0) + 1
            if echo:
                echo("%s  %s" % (row["host_wall_utc"][11:23], raw))
            if stop_after is not None and sum(counts.values()) >= stop_after:
                break
    return counts


def serial_lines(port, baud):
    import serial  # pyserial
    with serial.Serial(port, baud, timeout=1) as ser:
        while True:
            line = ser.readline()
            if line:
                yield line


def main(argv=None):
    p = argparse.ArgumentParser(description="Logger Serial penerima LoRa darat")
    p.add_argument("--port", help="mis. COM5 (Windows) atau /dev/ttyACM0")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--out", help="berkas CSV keluaran (bawaan lora_rx_<waktu>.csv)")
    p.add_argument("--list", action="store_true", help="tampilkan port Serial yang ada")
    args = p.parse_args(argv)
    if args.list:
        from serial.tools import list_ports
        for port in list_ports.comports():
            print(port.device, "-", port.description)
        return 0
    if not args.port:
        p.error("--port wajib (lihat --list)")
    out = args.out or default_out()
    if os.path.exists(out):
        print("Berkas sudah ada, tidak ditimpa: %s" % out, file=sys.stderr)
        return 2
    print("Log: %s  (Ctrl+C untuk berhenti; tunggu baris BOOT)" % os.path.abspath(out))
    try:
        run(serial_lines(args.port, args.baud), out)
    except KeyboardInterrupt:
        pass
    print("Selesai: %s" % os.path.abspath(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
