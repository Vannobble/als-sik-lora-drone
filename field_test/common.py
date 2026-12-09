"""Kontrak data karakterisasi. RSSI tetap raw; SNR utama adalah selisih raw."""

import json
import math
import os
import tempfile
from pathlib import Path

SCHEMA_VERSION = 1
RECORDING_VERSION = 2  # Kolom tambahan; pembaca tetap mendukung rekaman schema 1 lama.
UNITS_PER_DB = 1.9  # Estimasi SiK, sama dengan sniffer sebelumnya; bukan kalibrasi.
PARAMETERS = ("rssi", "remrssi", "snr_local", "snr_remote")
STATES = ("unknown", "usable", "critical", "lost", "recovery")
FIELDS = (
    "epoch", "elapsed_s", "sysid", "compid", "message_type", "sequence",
    "rssi", "remrssi", "noise", "remnoise", "snr_local", "snr_remote",
    "snr_local_est_db", "snr_remote_est_db", "rxerrors", "fixed", "txbuf",
    "radio_gap_s",
    "valid_radio", "invalid_reason",
)


def radio_raw(data):
    """Pertahankan raw termasuk sentinel 255 untuk arsip, bukan untuk keputusan."""
    values = {k: float(data[k]) for k in ("rssi", "remrssi", "noise", "remnoise")}
    if any(not math.isfinite(v) or not 0 <= v <= 255 for v in values.values()):
        raise ValueError("Nilai radio harus finite dalam skala raw 0..255")
    return values


def radio_values(data):
    values = radio_raw(data)
    invalid = [key for key, value in values.items() if value == 255]
    if invalid:
        raise ValueError("invalid/unknown (255): " + ", ".join(invalid))
    values["snr_local"] = values["rssi"] - values["noise"]
    values["snr_remote"] = values["remrssi"] - values["remnoise"]
    values["snr_local_est_db"] = values["snr_local"] / UNITS_PER_DB
    values["snr_remote_est_db"] = values["snr_remote"] / UNITS_PER_DB
    return values


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    path = Path(path)
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".json_", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_events(path):
    events = []
    with Path(path).open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if line.strip():
                try:
                    events.append(json.loads(line))
                except ValueError as exc:
                    raise ValueError(f"{path}:{number}: event JSON tidak lengkap/rusak") from exc
    return sorted(events, key=lambda e: e["elapsed_s"])


def percentile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q / 100
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def stats(values):
    if not values:
        return {"n": 0}
    return {"n": len(values), "min": min(values), "p05": percentile(values, 5),
            "median": percentile(values, 50), "p95": percentile(values, 95),
            "max": max(values), "mean": sum(values) / len(values)}
