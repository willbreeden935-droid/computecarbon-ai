"""Adaptive routing that learns from observed outcomes.

* Success rates are Beta posteriors per (model, category, complexity), backed off to
  (model, category) and (model, all) when a cell has little data. A model starts from a
  weak prior (default Beta(1, 1); optionally centred on an assumed rate, worth 4 observations),
  so observed outcomes quickly dominate assumptions.
* Complexity is classified from the task text with transparent rules (no model call).
* Selection: for each candidate starting model, the expected cost of the escalation chain
  "start model -> strongest model" is
      E[cost] = c_start + P(verifier rejects) * c_strong
  and the chain's chance of a correct final answer is
      P = p_start + (1 - p_start) * detect * p_strong
  where detect is how often the verifier catches a wrong answer (measured on the benchmark).
  The cheapest chain meeting the quality target wins. Thompson sampling (draw p from the
  posterior) explores; the plain posterior mean exploits.
* Verification: a format verifier (always available, checks the requested output format,
  refusals and empty answers) and, for benchmark tasks only, the deterministic grader.
  The format verifier cannot detect a well-formatted wrong answer; we say so.
"""
from __future__ import annotations

import json
import math
import random
import re
from dataclasses import dataclass, field

LEVELS = ("low", "medium", "high")
REFUSAL = re.compile(r"\b(i can(?:no|')t|i am unable|i'm unable|as an ai|i cannot help)\b", re.I)


def complexity(text: str, steps: int = 1) -> tuple[str, list[str]]:
    """Rule-based complexity: returns level and the reasons that fired."""
    t = text or ""
    why, s = [], 0
    if steps > 1 or re.search(r"\b(then|step by step|first\b.*\bthen|multi-step)\b", t, re.I):
        s += 2
        why.append("multi-step")
    if re.search(r"```|\b(python|function|code|sql|regex|debug)\b", t, re.I):
        s += 2
        why.append("code")
    if re.search(r"\d", t) and re.search(r"\b(compute|calculate|how many|percent|%|ratio|payback|roi|margin|convert|rounded|decimals?|what is the)\b", t, re.I):
        s += 1
        why.append("calculation")
    if re.search(r"\bjson\b", t, re.I):
        s += 1
        why.append("structured output")
    if len(t) > 1200:
        s += 1
        why.append("long input")
    level = "low" if s <= 1 else "medium" if s == 2 else "high"
    return level, why or ["short single-step request"]


def format_ok(text: str, task: dict | None = None, prompt: str | None = None) -> tuple[bool, str]:
    """Cheap verifier available for any real task.  Checks format, not correctness."""
    if not text or not text.strip():
        return False, "empty answer"
    if REFUSAL.search(text[:200]):
        return False, "refusal"
    p = (prompt or (task or {}).get("prompt") or "")
    g = (task or {}).get("grader")
    if g == "number" or re.search(r"reply with only the number", p, re.I):
        if not re.search(r"-?\d", text):
            return False, "no number in answer"
    if g == "json" or re.search(r"\bjson\b", p, re.I):
        m = re.search(r"\{.*\}", text, re.S)
        try:
            json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            m = None
        if not m:
            return False, "invalid JSON"
    if g == "label" and task:
        found = [c for c in task["choices"] if re.search(r"\b" + re.escape(c) + r"\b", text, re.I)]
        if len(found) != 1:
            return False, "not exactly one allowed label"
    if g == "python_tests" and "def " not in text:
        return False, "no function definition"
    mw = (task or {}).get("max_words")
    if mw and len(text.split()) > mw:
        return False, f"over {mw} words"
    return True, "format ok"


@dataclass
class Beta:
    a: float = 1.0
    b: float = 1.0

    @property
    def mean(self) -> float:
        return self.a / (self.a + self.b)

    @property
    def n(self) -> float:
        return self.a + self.b - 2

    def interval(self, z: float = 1.96) -> tuple[float, float]:
        m, v = self.mean, self.a * self.b / ((self.a + self.b) ** 2 * (self.a + self.b + 1))
        return max(0.0, m - z * math.sqrt(v)), min(1.0, m + z * math.sqrt(v))

    def sample(self, rng: random.Random) -> float:
        return rng.betavariate(self.a, self.b)


@dataclass
class Learner:
    prior_strength: float = 4.0                      # pseudo-observations behind an assumed rate
    priors: dict = field(default_factory=dict)     # model -> assumed success rate (optional)
    min_cell: int = 3                                # observations before a finer cell is trusted
    cells: dict = field(default_factory=dict)

    def _prior(self, model: str) -> Beta:
        p = self.priors.get(model)
        if p is None:
            return Beta(1.0, 1.0)
        # centred on the assumed rate (mean == p) but worth only a few observations,
        # so a handful of real outcomes overrides it
        return Beta(max(0.5, p * self.prior_strength), max(0.5, (1 - p) * self.prior_strength))

    def update(self, model: str, category: str, level: str, ok: bool) -> None:
        for key in ((model, category, level), (model, category, "*"), (model, "*", "*")):
            c = self.cells.setdefault(key, Beta(0.0, 0.0))
            c.a += ok
            c.b += 1 - ok

    def posterior(self, model: str, category: str, level: str) -> tuple[Beta, str]:
        pr = self._prior(model)
        for key, label in (((model, category, level), "model x category x complexity"),
                           ((model, category, "*"), "model x category"), ((model, "*", "*"), "model overall")):
            c = self.cells.get(key)
            if c and c.a + c.b >= self.min_cell:
                return Beta(pr.a + c.a, pr.b + c.b), f"observed ({label}, n={int(c.a + c.b)})"
        return pr, "prior only (no observations yet)"

    def to_json(self) -> dict:
        return {"|".join(k): [v.a, v.b] for k, v in self.cells.items()}

    @classmethod
    def from_rows(cls, rows: list[dict], levels: dict[str, str], **kw) -> "Learner":
        lr = cls(**kw)
        for r in rows:
            lr.update(r["model"], r["category"], levels.get(r["task"], "medium"), bool(r["ok"]))
        return lr


def choose(learner: Learner, models: list[dict], category: str, level: str, *, target: float = 0.8,
           detect: float = 0.5, cost_key: str = "cost", rng: random.Random | None = None) -> dict:
    """Pick a start model and an escalation model.

    models: [{"id", cost_key: expected objective per call}] (e.g. kWh, $, seconds or a blend).
    rng given -> Thompson sampling (exploration); otherwise posterior means.
    """
    p = {}
    src = {}
    for m in models:
        post, how = learner.posterior(m["id"], category, level)
        p[m["id"]] = post.sample(rng) if rng else post.mean
        src[m["id"]] = how
    strong = max(models, key=lambda m: (p[m["id"]], -m[cost_key]))
    best = None
    for m in sorted(models, key=lambda m: m[cost_key]):
        ps = p[m["id"]]
        if m is strong:
            exp_cost, final = m[cost_key], ps
            esc = None
        else:
            exp_cost = m[cost_key] + (1 - ps) * detect * strong[cost_key]   # verifier catches some failures
            final = ps + (1 - ps) * detect * p[strong["id"]]
            esc = strong["id"]
        cand = {"start": m["id"], "escalate_to": esc, "expected_cost": exp_cost, "expected_success": final,
                "p_start": ps, "p_start_source": src[m["id"]]}
        if final >= target and (best is None or exp_cost < best["expected_cost"]):
            best = cand
    if best is None:  # nothing meets the target: use the strongest model directly
        best = {"start": strong["id"], "escalate_to": None, "expected_cost": strong[cost_key],
                "expected_success": p[strong["id"]], "p_start": p[strong["id"]], "p_start_source": src[strong["id"]],
                "note": "no model is expected to meet the target; using the most reliable one"}
    return best
