"""Illustrative allocation of a water budget; not agronomic recommendations."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Stage:
    name: str
    demand_mm: int
    effective_rain_mm: int
    importance: float
    max_irrigation_mm: int

    def validate(self):
        if (not self.name or any(type(x) is not int or x < 0 for x in
                                (self.demand_mm, self.effective_rain_mm, self.max_irrigation_mm)) or
            self.demand_mm == 0 or not math.isfinite(self.importance) or self.importance < 0):
            raise ValueError(f"Invalid stage: {self.name!r}")

    def value(self, applied_mm):
        shortfall = max(0, self.demand_mm - self.effective_rain_mm - applied_mm)
        return self.importance * (1 - (shortfall / self.demand_mm) ** 2)


DEMO = (
    Stage("Establishment", 45, 20, 1.0, 30),
    Stage("Vegetative", 65, 25, 1.2, 35),
    Stage("Flowering", 90, 15, 3.0, 60),
    Stage("Grain filling", 55, 20, 1.7, 30),
)


def optimize(stages, budget_mm, step_mm=5):
    if (type(step_mm) is not int or type(budget_mm) is not int or
        step_mm < 1 or budget_mm < 0 or budget_mm // step_mm > 1000 or not stages):
        raise ValueError("Provide stages and a nonnegative budget of at most 1000 steps.")
    states = {0: (0., ())}
    for stage in stages:
        stage.validate()
        options = range(0, min(stage.max_irrigation_mm,
                               max(0, stage.demand_mm - stage.effective_rain_mm),
                               budget_mm) + 1, step_mm)
        new = {}
        for used, (score, prior) in sorted(states.items()):
            for applied in options:
                total = used + applied
                if total > budget_mm:
                    break
                candidate = (score + stage.value(applied), prior + (applied,))
                if total not in new or candidate[0] > new[total][0]:
                    new[total] = candidate
        states = new
    used, (score, allocation) = max(states.items(), key=lambda item: (item[1][0], -item[0]))
    # Round-robin equal shares with caps and redistribution of unused steps.
    equal_alloc = [0] * len(stages)
    cap = [min(s.max_irrigation_mm, max(0, s.demand_mm - s.effective_rain_mm)) for s in stages]
    remaining = budget_mm
    while remaining >= step_mm:
        progress = False
        for i in range(len(stages)):
            if remaining >= step_mm and equal_alloc[i] + step_mm <= cap[i]:
                equal_alloc[i] += step_mm
                remaining -= step_mm
                progress = True
        if not progress:
            break
    return {"kind": "illustrative stage allocation; unitless score, not predicted yield",
            "budget_mm": budget_mm, "step_mm": step_mm, "used_mm": used, "unused_mm": budget_mm-used,
            "score": score, "equal_allocation_score": sum(s.value(a) for s, a in zip(stages, equal_alloc)),
            "stages": [dict(name=s.name, applied_mm=a, equal_mm=e, assumed_demand_mm=s.demand_mm,
                            assumed_effective_rain_mm=s.effective_rain_mm, importance=s.importance,
                            max_irrigation_mm=s.max_irrigation_mm)
                       for s, a, e in zip(stages, allocation, equal_alloc)]}
