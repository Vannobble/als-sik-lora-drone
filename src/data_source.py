"""
data_source.py
Bagian dari DEMO src/main.py; pengujian lapangan membaca MAVLink asli lewat field_test/record.py.

Interface abstrak sumber data ALS + implementasi simulator.

Semua konsumer (main.py, signal_processor.py, dst) hanya boleh bergantung
pada interface DataSource & struktur LinkSample di sini -- bukan pada
implementasi konkretnya (simulator vs mavlink). Inilah yang membuat
penggantian sumber data (lihat config.DATA_SOURCE) tidak mengubah kode
di layer processing sama sekali.

mavlink_reader.py mengimplementasikan interface yang sama untuk data nyata
dari Pixhawk.
"""

import random
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class Scenario(str, Enum):
    GRADUAL = "gradual"
    FLUCTUATION = "fluctuation"
    SUDDEN = "sudden"


@dataclass
class LinkSample:
    """Satu titik data mentah dari sumber ALS (simulator ATAU Pixhawk nyata).

    latitude/longitude/altitude bersifat opsional (None jika sumber data
    tidak menyediakannya, mis. simulator) -- hanya dipakai sebagai data
    pendukung logging, bukan input algoritma ALS.
    """

    timestamp: str
    source: str          # "simulator" | "mavlink"
    rssi: float
    remrssi: float
    noise: float
    remnoise: float
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    altitude: Optional[float] = None

    def to_dict(self) -> dict:
        return asdict(self)


class DataSource(ABC):
    """Interface abstrak sumber data ALS."""

    @abstractmethod
    def get_sample(self) -> LinkSample:
        ...

    def close(self) -> None:
        """Override jika sumber data perlu cleanup (mis. tutup koneksi serial)."""
        pass


class SimulatedDataSource(DataSource):
    """Sumber data simulasi untuk tiga skenario link RF (dipakai saat
    config.DATA_SOURCE == "simulator", sebelum Pixhawk tersedia / untuk
    pengujian pipeline tanpa hardware)."""

    RSSI_MIN, RSSI_MAX = 0.0, 100.0
    NOISE_MIN, NOISE_MAX_NORMAL = 15.0, 35.0
    NOISE_MAX_DEGRADED = 45.0

    def __init__(self, scenario: str, seed: int = None):
        self.scenario = Scenario(scenario)
        self._rng = random.Random(seed)
        self._step = 0
        self._rssi = 100.0
        self._noise = 25.0
        self._remrssi_offset = -3.0
        self._remnoise_offset = 2.0

    def _next_rssi(self) -> float:
        if self.scenario == Scenario.GRADUAL:
            drop = self._rng.uniform(1.0, 3.0)
            self._rssi = max(20.0, self._rssi - drop)
        elif self.scenario == Scenario.FLUCTUATION:
            delta = self._rng.uniform(-6.0, 4.0)
            self._rssi = self._rssi + delta
        elif self.scenario == Scenario.SUDDEN:
            if self._step < 6:
                self._rssi -= self._rng.uniform(0.5, 1.5)
            elif self._step == 6:
                self._rssi -= self._rng.uniform(30.0, 40.0)
            else:
                self._rssi += self._rng.uniform(-2.0, 2.0)

        self._rssi = max(self.RSSI_MIN, min(self.RSSI_MAX, self._rssi))
        jitter = self._rng.uniform(-1.0, 1.0)
        noisy = max(self.RSSI_MIN, min(self.RSSI_MAX, self._rssi + jitter))
        return round(noisy, 2)

    def _next_noise(self, rssi_dropped_significantly: bool) -> float:
        if rssi_dropped_significantly:
            self._noise = min(self.NOISE_MAX_DEGRADED,
                               self._noise + self._rng.uniform(0.0, 2.0))
        else:
            self._noise += self._rng.uniform(-0.5, 0.5)
            self._noise = max(self.NOISE_MIN, min(self.NOISE_MAX_NORMAL, self._noise))
        return round(self._noise, 2)

    def get_sample(self) -> LinkSample:
        prev_rssi = self._rssi
        rssi = self._next_rssi()
        dropped = (prev_rssi - self._rssi) > 2.0
        noise = self._next_noise(dropped)

        remrssi = round(max(self.RSSI_MIN, min(self.RSSI_MAX,
                     rssi + self._remrssi_offset + self._rng.uniform(-2.0, 2.0))), 2)
        remnoise = round(max(self.NOISE_MIN, min(self.NOISE_MAX_DEGRADED,
                     noise + self._remnoise_offset + self._rng.uniform(-1.0, 1.0))), 2)

        self._step += 1

        return LinkSample(
            timestamp=datetime.now().isoformat(timespec="milliseconds"),
            source="simulator",
            rssi=rssi,
            remrssi=remrssi,
            noise=noise,
            remnoise=remnoise,
            latitude=None,
            longitude=None,
            altitude=None,
        )


def sleep_between_samples(interval_s: float) -> None:
    """Helper kecil supaya main.py tidak perlu import `time` hanya untuk ini."""
    time.sleep(interval_s)
