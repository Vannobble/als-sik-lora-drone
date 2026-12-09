"""
logger.py
Tanggung jawab: CSV logging real-time.

- Nama file otomatis: rf_log_YYYY-MM-DD_HHMMSS.csv
- Data ditulis + di-flush setiap sample (bukan cuma saat program selesai)
- close() harus dipanggil saat shutdown (main.py menangani KeyboardInterrupt)
"""

import csv
import os
from datetime import datetime

FIELDNAMES = [
    "timestamp",
    "latitude", "longitude", "altitude",
    "rssi", "remrssi", "noise", "remnoise",
    "snr_local", "snr_remote",
    "ewma_rssi", "threshold_rssi",
    "ewma_remrssi", "threshold_remrssi",
    "ewma_snr_local", "threshold_snr_local",
    "ewma_snr_remote", "threshold_snr_remote",
    "hardfloor_rssi", "hardfloor_remrssi",
    "hardfloor_snr_local", "hardfloor_snr_remote",
    "decision_rssi", "decision_remrssi",
    "decision_snr_local", "decision_snr_remote",
    "combination_mode", "final_decision", "switch",
    "sampling_interval_ms",
    "detection_mode", "first_trigger", "latched", "armed",
]


class CsvLogger:
    def __init__(self, log_dir: str):
        os.makedirs(log_dir, exist_ok=True)
        filename = datetime.now().strftime("rf_log_%Y-%m-%d_%H%M%S.csv")
        self.filepath = os.path.join(log_dir, filename)

        self._file = open(self.filepath, mode="w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=FIELDNAMES)
        self._writer.writeheader()
        self._file.flush()

        print(f"[CSV Logger] Menulis ke: {self.filepath}")

    def write_row(self, row: dict) -> None:
        self._writer.writerow(row)
        self._file.flush()  # tulis segera, jangan tunggu buffer/exit program

    def close(self) -> None:
        if not self._file.closed:
            self._file.close()
            print(f"[CSV Logger] File ditutup: {self.filepath}")
