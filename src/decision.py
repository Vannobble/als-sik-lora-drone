"""
decision.py
Tanggung jawab: kombinasi keputusan.

Level 1 (per parameter):
    parameter_bad = EWMA_BAD OR HARD_FLOOR_BAD

Level 2 (antar parameter -- RSSI, REMRSSI, SNR_local, SNR_remote):
    AND      -> semua parameter BAD baru SWITCH
    OR       -> satu parameter BAD saja sudah SWITCH
    MAJORITY -> mayoritas (>= setengah + 1, dari 4 parameter berarti >= 3) BAD baru SWITCH
"""

from dataclasses import dataclass
from typing import Dict


@dataclass
class ParameterStatus:
    name: str
    ewma_bad: bool
    hard_floor_bad: bool

    @property
    def is_bad(self) -> bool:
        return self.ewma_bad or self.hard_floor_bad

    @property
    def status_str(self) -> str:
        return "BAD" if self.is_bad else "GOOD"


@dataclass
class FinalDecision:
    parameters: Dict[str, ParameterStatus]
    combination_mode: str
    bad_count: int
    total_count: int
    switch: bool

    @property
    def link_status_str(self) -> str:
        return "DEGRADED" if self.switch else "GOOD"

    @property
    def switch_str(self) -> str:
        return "YES" if self.switch else "NO"


def evaluate_parameter(name: str, ewma_bad: bool, hard_floor_bad: bool) -> ParameterStatus:
    return ParameterStatus(name=name, ewma_bad=ewma_bad, hard_floor_bad=hard_floor_bad)


def combine_decision(parameters: Dict[str, ParameterStatus], mode: str) -> FinalDecision:
    """mode: "AND" | "OR" | "MAJORITY" (didefinisikan sebagai bad_count > total/2,
    yaitu strict majority -- untuk 4 parameter berarti minimal 3 dari 4 BAD)."""

    bad_flags = [p.is_bad for p in parameters.values()]
    if len(bad_flags) != 4:
        raise ValueError("Kombinasi keputusan memerlukan empat indikator lengkap")
    bad_count = sum(bad_flags)
    total_count = len(bad_flags)

    mode = mode.upper()
    if mode == "AND":
        switch = all(bad_flags)
    elif mode == "OR":
        switch = any(bad_flags)
    elif mode == "MAJORITY":
        switch = bad_count > total_count / 2
    else:
        raise ValueError(f"COMBINATION_MODE tidak dikenal: {mode!r} "
                          f"(harus 'AND', 'OR', atau 'MAJORITY')")

    return FinalDecision(
        parameters=parameters,
        combination_mode=mode,
        bad_count=bad_count,
        total_count=total_count,
        switch=switch,
    )
