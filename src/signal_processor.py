"""
signal_processor.py
Tanggung jawab: menghitung SNR dari data RADIO_STATUS mentah.

SNR_local  = RSSI - Noise
SNR_remote = REMRSSI - REMNoise

Tidak mengubah nilai raw pada LinkSample -- hanya menambahkan hasil
perhitungan di struktur terpisah (ProcessedSample).
"""

from dataclasses import dataclass
import math

try:
    from .data_source import LinkSample
except ImportError:
    from data_source import LinkSample


@dataclass
class ProcessedSample:
    link: LinkSample
    snr_local: float
    snr_remote: float


def compute_snr(sample: LinkSample) -> ProcessedSample:
    if any(not math.isfinite(v) or not 0 <= v < 255
           for v in (sample.rssi, sample.remrssi, sample.noise, sample.remnoise)):
        raise ValueError("Field radio harus finite 0–254; sentinel 255 bukan sinyal valid")
    snr_local = sample.rssi - sample.noise
    snr_remote = sample.remrssi - sample.remnoise
    return ProcessedSample(
        link=sample,
        snr_local=snr_local,
        snr_remote=snr_remote,
    )
