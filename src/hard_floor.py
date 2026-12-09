"""
hard_floor.py
Tanggung jawab: evaluasi Hard Floor (batas kritis) per parameter.

sample <= hard_floor -> BAD
sample >  hard_floor -> GOOD

PENTING: nilai hard floor diambil dari config.py dan HANYA untuk
debugging/simulasi. Nilai final harus diperoleh dari karakterisasi RF
empiris (lihat briefing STEP 4/8) -- jangan dianggap sudah valid.
"""

from dataclasses import dataclass
import math


@dataclass
class HardFloorResult:
    sample: float
    floor: float

    @property
    def is_bad(self) -> bool:
        return self.sample <= self.floor


class HardFloor:
    """Satu instance = satu parameter, dengan nilai floor tetap (dari config)."""

    def __init__(self, floor_value: float):
        if not math.isfinite(floor_value):
            raise ValueError("Hard Floor harus finite")
        self.floor_value = floor_value

    def evaluate(self, sample: float) -> HardFloorResult:
        if not math.isfinite(sample):
            raise ValueError("Sampel Hard Floor harus finite")
        return HardFloorResult(sample=sample, floor=self.floor_value)
