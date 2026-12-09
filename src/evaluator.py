"""Evaluator deterministik ALS; tidak mengakses serial, GPIO, atau LoRa."""

from dataclasses import dataclass
import math

try:
    from .ewma import EwmaJacobson
    from .hard_floor import HardFloor
    from .decision import combine_decision, evaluate_parameter
except ImportError:  # Pemanggilan langsung python src/main.py.
    from ewma import EwmaJacobson
    from hard_floor import HardFloor
    from decision import combine_decision, evaluate_parameter

PARAMETERS = ("rssi", "remrssi", "snr_local", "snr_remote")


@dataclass
class Evaluation:
    valid: bool
    reason: str
    ewma: dict
    hard_floor: dict
    parameters: dict
    decision: object
    ready: bool
    armed: bool
    first_trigger: bool
    latched: bool


class AlsEvaluator:
    def __init__(self, alpha=0.125, beta=0.25, u=4.0, mode="A", combination="OR", floors=None):
        mode, combination = mode.upper(), combination.upper()
        if mode not in ("A", "B", "C") or combination not in ("OR", "AND", "MAJORITY"):
            raise ValueError("Mode harus A/B/C; kombinasi harus OR/AND/MAJORITY")
        if mode in ("B", "C") and floors is None:
            raise ValueError("Mode B/C memerlukan empat Hard Floor eksplisit; tidak memakai nilai simulator otomatis")
        if floors is not None and set(floors) != set(PARAMETERS):
            raise ValueError("Hard Floor harus berisi tepat empat parameter RF")
        self.mode, self.combination = mode, combination
        self.estimators = {p: EwmaJacobson(alpha, beta, u) for p in PARAMETERS}
        self.floors = {p: HardFloor(float(v)) for p, v in (floors or {}).items()}
        self.latched = False

    def evaluate(self, values, armed=True):
        try:
            if set(values) != set(PARAMETERS):
                raise ValueError("Empat indikator harus lengkap")
            values = {p: float(values[p]) for p in PARAMETERS}
            if not all(math.isfinite(v) for v in values.values()):
                raise ValueError("Indikator harus finite")
        except (ValueError, TypeError) as exc:
            # Seluruh state tetap sama ketika satu indikator tidak valid.
            return Evaluation(False, str(exc), {}, {}, {}, None, False, armed, False, self.latched)
        ewma = {p: self.estimators[p].update(v) for p, v in values.items()}
        hf = {p: floor.evaluate(values[p]) for p, floor in self.floors.items()}
        statuses = {p: evaluate_parameter(p,
                    ewma[p].is_bad if self.mode in ("A", "C") else False,
                    hf[p].is_bad if self.mode in ("B", "C") else False) for p in PARAMETERS}
        decision = combine_decision(statuses, self.combination)
        ready = all(e.warmed_up for e in ewma.values())
        trigger = bool(armed and ready and decision.switch and not self.latched)
        self.latched = self.latched or trigger
        return Evaluation(True, "", ewma, hf, statuses, decision, ready, armed, trigger, self.latched)
