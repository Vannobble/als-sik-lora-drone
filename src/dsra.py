"""
dsra.py
Tanggung jawab: adaptive sampling (DSRA) -- BUKAN basis keputusan switching,
hanya mengatur seberapa sering sampling dilakukan.

Konsep:
    link stabil       -> sampling interval = E (lebih jarang)
    link berubah/BAD  -> sampling interval = S (lebih cepat)

E dan S diambil dari config.py (dalam ms). PENTING: nilai S masih awal/dugaan
dan perlu diuji ulang (lihat briefing STEP 7/10) -- jangan dikunci sebagai
nilai final.
"""

from dataclasses import dataclass


@dataclass
class DsraState:
    interval_ms: float
    mode: str  # "stable" (E) | "fast" (S)

    @property
    def interval_s(self) -> float:
        return self.interval_ms / 1000.0


class Dsra:
    def __init__(self, e_ms: float, s_ms: float):
        self.e_ms = e_ms
        self.s_ms = s_ms

    def next_interval(self, any_parameter_bad: bool) -> DsraState:
        """any_parameter_bad: True jika ada minimal satu parameter dalam
        kondisi BAD (EWMA atau Hard Floor) pada sample saat ini -- dipakai
        sebagai sinyal "kondisi berubah/degradasi", terlepas dari
        combination_mode yang dipakai Decision Engine untuk keputusan
        switching aktual."""
        if any_parameter_bad:
            return DsraState(interval_ms=self.s_ms, mode="fast")
        return DsraState(interval_ms=self.e_ms, mode="stable")
