"""
ewma.py
Tanggung jawab: algoritma EWMA Jacobson.

Error      = Sample - Estimated_prev
Estimated  = Estimated_prev + alpha * Error
Deviation  = Deviation_prev + beta * (|Error| - Deviation_prev)
Threshold_t = Estimated_prev - u * Deviation_prev
Evaluasi Sample < Threshold_t dilakukan sebelum pembaruan state.

Sengaja dipisah sebagai class independen (tidak menyentuh serial/MAVLink
sama sekali) supaya mudah diuji unit-test terpisah -- lihat briefing STEP 6.
"""

from dataclasses import dataclass
from typing import Optional
import math


@dataclass
class EwmaResult:
    sample: float
    estimated: float
    deviation: float
    threshold: float
    warmed_up: bool
    estimated_before: float
    deviation_before: float

    @property
    def is_bad(self) -> bool:
        """Sampel pertama hanya inisialisasi; nilai konstan bukan BAD."""
        if not self.warmed_up:
            return False
        return self.sample < self.threshold


class EwmaJacobson:
    """Satu instance = satu parameter (mis. RSSI, REMRSSI, SNR_local, SNR_remote).
    State (estimated/deviation) di-maintain per instance -- jangan dibagi
    antar parameter berbeda."""

    def __init__(self, alpha: float, beta: float, u: float):
        if not all(math.isfinite(v) for v in (alpha, beta, u)):
            raise ValueError("Parameter EWMA harus finite")
        if not 0 < alpha <= 1 or not 0 < beta <= 1 or u < 0:
            raise ValueError("EWMA memerlukan 0 < alpha,beta <= 1 dan u >= 0")
        self.alpha = alpha
        self.beta = beta
        self.u = u
        self._estimated: Optional[float] = None
        self._deviation: float = 0.0
        self._warmed_up: bool = False

    def update(self, sample: float) -> EwmaResult:
        if not math.isfinite(sample):
            raise ValueError("Sampel EWMA harus finite")
        if self._estimated is None:
            # inisialisasi di sample pertama: anggap estimasi = sample,
            # deviation = 0, supaya tidak ada lonjakan error palsu di awal.
            self._estimated = sample
            self._deviation = 0.0
            warmed_up_this_call = False
            before, deviation_before, threshold = sample, 0.0, sample
        else:
            before, deviation_before = self._estimated, self._deviation
            threshold = before - self.u * deviation_before
            error = sample - self._estimated
            self._estimated = self._estimated + self.alpha * error
            self._deviation = self._deviation + self.beta * (abs(error) - self._deviation)
            warmed_up_this_call = True

        self._warmed_up = True  # sample berikutnya (ke-2 dst) sudah dianggap warmed up

        return EwmaResult(
            sample=sample,
            estimated=self._estimated,
            deviation=self._deviation,
            threshold=threshold,
            warmed_up=warmed_up_this_call,
            estimated_before=before,
            deviation_before=deviation_before,
        )
