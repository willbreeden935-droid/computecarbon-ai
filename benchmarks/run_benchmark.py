"""Reproducible benchmark of AI models on graded business tasks (the Benchmark Laboratory).

Backends
  * llamacpp  - local GGUF files through llama-cpp-python (used for the published run)
  * ollama    - a local Ollama server
  * litellm   - any API model through LiteLLM (needs your own API keys; see API_SETUP.md)

For each model x task x trial it records input, output and reasoning tokens, latency,
retries, completion status, an objective quality score, energy and emissions, the
model version (file digest or API model string) and a timestamp.

Energy is reported honestly:
  * local runs: CodeCarbon. Without hardware power counters (no RAPL, no GPU) CodeCarbon
    estimates CPU power from the processor's rated power, so the label is "modeled".
  * API runs: EcoLogits estimate, label "modeled". Local meters never measure remote servers.

Usage
  python benchmarks/run_benchmark.py --backend llamacpp --gguf smollm2-360m=/path/a.gguf ... --trials 3
  python benchmarks/run_benchmark.py --backend litellm --models anthropic/claude-haiku-5-5 --trials 1
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
SYSTEM = "You are a precise assistant for business and sustainability work. Follow the requested output format exactly."
MAX_TOKENS = 384
MAX_RETRIES = 1  # one re-ask when the reply can't be parsed in the required format
US_GRID_KG_PER_KWH = 0.384   # EcoLogits/ADEME USA annual mix, same factor the site uses for "USA"
ELECTRICITY_USD_PER_KWH = 0.13  # assumed US commercial average, user-editable on the site


def load_tasks() -> list[dict]:
    return [json.loads(l) for l in (HERE / "tasks.jsonl").read_text().splitlines() if l.strip()]


# ---------------------------------------------------------------- grading
def _strip_think(text: str) -> tuple[str, str]:
    think = "".join(re.findall(r"<think>(.*?)</think>", text, re.S))
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip(), think


def _json_obj(text: str):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def parseable(task: dict, text: str) -> bool:
    """Format check used for the retry policy (not the correctness check)."""
    g = task["grader"]
    if g == "number":
        return bool(re.search(r"-?\d", text))
    if g == "json":
        return isinstance(_json_obj(text), dict)
    if g == "label":
        return any(c.lower() in text.lower() for c in task["choices"])
    if g == "python_tests":
        return "def " in text
    return bool(text.strip())


def grade(task: dict, text: str) -> float:
    """Return a quality score in [0, 1]. Deterministic; no model grades itself."""
    g, a = task["grader"], task["answer"]
    if task.get("max_words") and len(text.split()) > task["max_words"]:
        return 0.0
    if g == "number":
        nums = re.findall(r"-?\d[\d,]*\.?\d*", text)
        if not nums:
            return 0.0
        try:
            v = float(nums[-1].replace(",", "").rstrip("."))
        except ValueError:
            return 0.0
        return float(abs(v - a) <= task.get("tol", 0))
    if g == "regex":
        return float(re.search(a, text.strip()) is not None)
    if g == "contains_all":
        return float(all(s.lower() in text.lower() for s in a))
    if g == "label":
        found = [c for c in task["choices"] if re.search(r"\b" + re.escape(c) + r"\b", text, re.I)]
        return float(len(found) == 1 and found[0].lower() == a.lower())
    if g == "json":
        obj = _json_obj(text)
        if not isinstance(obj, dict):
            return 0.0
        hits = 0
        for k, v in a.items():
            got = obj.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                try:
                    hits += abs(float(str(got).replace(",", "").replace("$", "")) - v) <= 1e-6 * max(1, abs(v))
                except (TypeError, ValueError):
                    pass
            else:
                hits += str(got).strip().lower() == str(v).strip().lower()
        return hits / len(a)  # partial credit per field; "complete" needs 1.0
    if g == "python_tests":
        m = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
        code = (m.group(1) if m else text) + "\n" + a + "\n"
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            f.write(code)
        try:
            return float(subprocess.run([sys.executable, "-I", f.name], capture_output=True, timeout=20).returncode == 0)
        except subprocess.TimeoutExpired:
            return 0.0
    raise ValueError(g)


# ---------------------------------------------------------------- backends
class Backend:
    name = "base"

    def version(self, model: str) -> str:
        return model

    def chat(self, model: str, prompt: str, seed: int, temperature: float) -> dict:
        raise NotImplementedError


class LlamaCpp(Backend):
    name = "llamacpp"

    def __init__(self, files: dict[str, str], threads: int = 4):
        self.files, self.threads, self._m, self._cur, self._digest = files, threads, None, None, {}

    def version(self, model):
        if model not in self._digest:
            h = hashlib.sha256()
            with open(self.files[model], "rb") as f:
                for b in iter(lambda: f.read(1 << 22), b""):
                    h.update(b)
            self._digest[model] = f"{Path(self.files[model]).name} sha256:{h.hexdigest()[:16]}"
        return self._digest[model]

    def chat(self, model, prompt, seed, temperature):
        from llama_cpp import Llama
        if self._cur != model:
            self._m = Llama(model_path=self.files[model], n_ctx=2048, n_threads=self.threads, seed=seed, verbose=False)
            self._cur = model
        sys_msg = SYSTEM + (" /no_think" if "qwen3" in model else "")
        self._m.set_seed(seed)
        r = self._m.create_chat_completion(messages=[{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}],
                                           temperature=temperature, max_tokens=MAX_TOKENS, seed=seed)
        raw = r["choices"][0]["message"]["content"] or ""
        text, think = _strip_think(raw)
        rt = len(self._m.tokenize(think.encode())) if think.strip() else 0
        return {"text": text, "input_tokens": r["usage"]["prompt_tokens"], "output_tokens": r["usage"]["completion_tokens"],
                "reasoning_tokens": rt, "api_cost_usd": 0.0}


class Ollama(Backend):
    name = "ollama"

    def __init__(self, host="http://localhost:11434"):
        self.host = host

    def chat(self, model, prompt, seed, temperature):
        req = urllib.request.Request(f"{self.host}/api/chat", method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"model": model, "stream": False, "keep_alive": "10m",
                                                      "options": {"temperature": temperature, "seed": seed, "num_predict": MAX_TOKENS},
                                                      **({"think": False} if model.startswith("qwen3") else {}),
                                                      "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]}).encode())
        with urllib.request.urlopen(req, timeout=600) as r:
            d = json.loads(r.read())
        text, think = _strip_think(d.get("message", {}).get("content", ""))
        ns = 1e-9
        return {"text": text, "input_tokens": d.get("prompt_eval_count", 0), "output_tokens": d.get("eval_count", 0),
                "reasoning_tokens": None, "api_cost_usd": 0.0, "token_source": "provider-reported (Ollama counts)",
                "load_s": (d.get("load_duration") or 0) * ns, "prefill_s": (d.get("prompt_eval_duration") or 0) * ns,
                "decode_s": (d.get("eval_duration") or 0) * ns}

    def warm(self, model):
        """Load the model before timing so load time is not charged to the first task."""
        self.chat(model, "Reply with OK.", seed=0, temperature=0)

    def version(self, model):
        try:
            req = urllib.request.Request(f"{self.host}/api/show", method="POST", headers={"Content-Type": "application/json"},
                                         data=json.dumps({"model": model}).encode())
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.loads(r.read())
            det = d.get("details", {})
            return f"{model} {det.get('parameter_size', '')} {det.get('quantization_level', '')} digest {str(d.get('digest', ''))[:12]}".strip()
        except Exception:
            return model


class LiteLLMBackend(Backend):
    """API models through LiteLLM. Cost comes from LiteLLM's price map; energy from EcoLogits."""
    name = "litellm"

    def __init__(self, gateway=None):
        from computecarbon.gateway import Gateway
        self.gw = gateway or Gateway()

    def chat(self, model, prompt, seed, temperature):
        r = self.gw.complete(model, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
                             temperature=temperature, max_tokens=MAX_TOKENS, seed=seed)
        return {"text": r.text, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
                "reasoning_tokens": r.reasoning_tokens, "api_cost_usd": r.cost_usd, "kwh_api": r.kwh, "model_version": r.model_version}


# ---------------------------------------------------------------- energy
class Meter:
    def __init__(self):
        self.tr = None
        try:
            from codecarbon import OfflineEmissionsTracker
            self.tr = OfflineEmissionsTracker(country_iso_code="USA", log_level="error", output_methods=[],
                                              measure_power_secs=1, tracking_mode="process")
            self.tr.start()
            self.method = "modeled (CodeCarbon CPU estimate; no hardware power counters on this machine)"
            import os
            if os.path.exists("/sys/class/powercap/intel-rapl"):
                self.method = "measured (CodeCarbon, Intel RAPL counters)"
        except Exception as e:  # pragma: no cover
            self.method = f"unavailable ({type(e).__name__})"

    def run(self, key, fn):
        t0 = time.perf_counter()
        if self.tr:
            self.tr.start_task(key)
        out = fn()
        sec = time.perf_counter() - t0
        kwh = None
        if self.tr:
            d = self.tr.stop_task()
            kwh = d.energy_consumed
        return out, kwh, sec

    def close(self):
        if self.tr:
            try:
                self.tr.stop()
            except Exception:
                pass


# ---------------------------------------------------------------- runner
def run_one(backend: Backend, meter: Meter, model: str, task: dict, trial: int, temperature: float) -> dict:
    steps = task.get("steps") or [task["prompt"]]
    tot = {"input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0, "seconds": 0.0, "kwh": 0.0, "api_cost_usd": 0.0}
    extra = {"kwh_gross": 0.0, "kwh_prefill": 0.0, "kwh_decode": 0.0, "prefill_s": 0.0, "decode_s": 0.0, "load_s": 0.0}
    has = set()
    attempts, text, kwh_known = 0, "", True
    prev = ""
    for si, step in enumerate(steps):
        prompt = step.replace("{prev}", prev)
        for a in range(MAX_RETRIES + 1):
            attempts += 1
            out, kwh, sec = meter.run(f"{model}/{task['id']}/{trial}/{si}/{a}",
                                      lambda: backend.chat(model, prompt, seed=1000 * trial + 17 * si + a, temperature=temperature))
            for k in ("input_tokens", "output_tokens", "api_cost_usd"):
                tot[k] += out.get(k) or 0
            tot["reasoning_tokens"] += out.get("reasoning_tokens") or 0
            for k in ("prefill_s", "decode_s", "load_s"):
                if out.get(k) is not None:
                    extra[k] += out[k]
                    has.add(k)
            for k, v in (out.get("_energy") or {}).items():
                if k in extra and v is not None:
                    extra[k] += v
                    has.add(k)
            tot["seconds"] += sec
            kwh = out.get("kwh_api", kwh)
            if kwh is None:
                kwh_known = False
            else:
                tot["kwh"] += kwh
            text = out["text"]
            last_step = si == len(steps) - 1
            ok_fmt = parseable(task, text) if last_step else bool(_json_obj(text) or text.strip())
            if ok_fmt:
                break
        prev = text
    q = grade(task, text)
    kwh = tot["kwh"] if kwh_known else None
    return {"model": model, "model_version": out.get("model_version") or backend.version(model), "task": task["id"],
            "task_type": task["task_type"], "category": task.get("category", task["task_type"]), "trial": trial,
            "quality": q, "ok": q >= 1.0, "retries": attempts - len(steps), "attempts": attempts,
            "input_tokens": tot["input_tokens"], "output_tokens": tot["output_tokens"], "reasoning_tokens": tot["reasoning_tokens"],
            "seconds": round(tot["seconds"], 3), "kwh": kwh, "kg_co2e": None if kwh is None else kwh * US_GRID_KG_PER_KWH,
            "api_cost_usd": tot["api_cost_usd"], **{k: round(v, 9) for k, v in extra.items() if k in has},
            "token_source": out.get("token_source", "provider-reported" if backend.name == "litellm" else "counted by the model's own tokenizer"),
            "electricity_cost_usd": None if kwh is None or backend.name == "litellm" else kwh * ELECTRICITY_USD_PER_KWH,
            "answer": text[:400], "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def summarize(rows: list[dict]) -> list[dict]:
    out = []
    groups = sorted({(r["model"], r["category"]) for r in rows} | {(r["model"], "all") for r in rows})
    for m, c in groups:
        sub = [r for r in rows if r["model"] == m and (c == "all" or r["category"] == c)]
        k = sum(r["ok"] for r in sub)
        kwh = [r["kwh"] for r in sub if r["kwh"] is not None]
        lo, hi = wilson(k, len(sub))
        cost = sum((r["api_cost_usd"] or 0) + (r["electricity_cost_usd"] or 0) for r in sub)
        out.append({"model": m, "category": c, "n": len(sub), "successes": k, "success_rate": k / len(sub),
                    "success_ci95": [lo, hi], "quality_mean": statistics.mean(r["quality"] for r in sub),
                    "retries": sum(r["retries"] for r in sub),
                    "seconds_mean": statistics.mean(r["seconds"] for r in sub),
                    "seconds_p50": statistics.median(r["seconds"] for r in sub),
                    "output_tokens_mean": statistics.mean(r["output_tokens"] for r in sub),
                    "kwh_total": sum(kwh) if kwh else None,
                    # per SUCCESSFUL task, counting failed attempts and retries in the numerator
                    "kwh_per_success": (sum(kwh) / k) if kwh and k else None,
                    "kg_per_success": (sum(kwh) * US_GRID_KG_PER_KWH / k) if kwh and k else None,
                    "cost_per_success_usd": (cost / k) if k else None,
                    "seconds_per_success": (sum(r["seconds"] for r in sub) / k) if k else None})
    return out


def pareto(summary: list[dict], keys=("cost_per_success_usd", "kwh_per_success", "seconds_per_success")) -> list[str]:
    """Models not dominated on (higher success rate, lower cost/energy/latency per success)."""
    allrows = [s for s in summary if s["category"] == "all" and s["successes"]]
    front = []
    for a in allrows:
        dom = False
        for b in allrows:
            if b is a:
                continue
            better_eq = b["success_rate"] >= a["success_rate"] and all((b[k] or 0) <= (a[k] or 0) for k in keys)
            strictly = b["success_rate"] > a["success_rate"] or any((b[k] or 0) < (a[k] or 0) for k in keys)
            if better_eq and strictly:
                dom = True
                break
        if not dom:
            front.append(a["model"])
    return front


def run(backend: Backend, models: list[str], trials: int, temperature: float = 0.7, tasks=None, progress=print,
        checkpoint: Path | None = None, meter=None) -> dict:
    """Run every model x trial x task. With a checkpoint file, each finished row is appended
    as one JSON line and rows already in the file are reused, so a stopped run can resume."""
    tasks = tasks or load_tasks()
    meter = meter or Meter()
    done = {}
    if checkpoint and Path(checkpoint).exists():
        for line in Path(checkpoint).read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                done[(r["model"], r["trial"], r["task"])] = r
    rows = []
    try:
        for m in models:
            if hasattr(backend, "warm"):
                backend.warm(m)
            for k in range(trials):
                for t in tasks:
                    r = done.get((m, k, t["id"]))
                    if r is None:
                        r = run_one(backend, meter, m, t, k, temperature)
                        if checkpoint:
                            with open(checkpoint, "a") as f:
                                f.write(json.dumps(r) + "\n")
                    rows.append(r)
                progress(f"{m}: trial {k + 1}/{trials} done")
    finally:
        meter.close()
    s = summarize(rows)
    try:
        import llama_cpp
        llv = llama_cpp.__version__
    except Exception:
        llv = None
    return {"rows": rows, "summary": s, "pareto": pareto(s), "trials": trials, "temperature": temperature,
            "n_tasks": len(tasks), "backend": backend.name, "energy_method": meter.method,
            "grid_kg_per_kwh": US_GRID_KG_PER_KWH, "electricity_usd_per_kwh": ELECTRICITY_USD_PER_KWH,
            "max_retries": MAX_RETRIES, "max_tokens": MAX_TOKENS,
            "meter": meter.describe() if hasattr(meter, "describe") else {"method": meter.method},
            "environment": {"cpu": platform.processor() or platform.machine(), "python": platform.python_version(),
                            "os": platform.platform(), "llama_cpp_python": llv},
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}


def write_report(res: dict, path: Path, labels: dict | None = None):
    labels = labels or {}
    f6 = lambda v: "n/a" if v is None else f"{v * 1000:.3f}"
    lines = ["# Benchmark run", "",
             f"Run {res['timestamp']} · backend {res['backend']} · {res['n_tasks']} tasks × {res['trials']} trials · temperature {res['temperature']}",
             f"Energy: {res['energy_method']}. CO2e uses {res['grid_kg_per_kwh']} kg/kWh (US annual average).", "",
             "| Model | n | Success (95% CI) | Mean quality | Retries | Wh per success | Seconds per success | Pareto |",
             "|---|---|---|---|---|---|---|---|"]
    for s in res["summary"]:
        if s["category"] != "all":
            continue
        lo, hi = s["success_ci95"]
        name = labels.get(s["model"], s["model"])
        lines.append(f"| {name} | {s['n']} | {s['success_rate']:.0%} ({lo:.0%}–{hi:.0%}) | {s['quality_mean']:.2f} | {s['retries']} "
                     f"| {f6(s['kwh_per_success'])} | {s['seconds_per_success'] or 0:.2f} | {'yes' if s['model'] in res['pareto'] else ''} |")
    path.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["llamacpp", "ollama", "litellm"], default="ollama")
    ap.add_argument("--models", nargs="*", default=[])
    ap.add_argument("--gguf", nargs="*", default=[], help="name=/path/model.gguf for the llamacpp backend")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--out", default=str(HERE / "results.json"))
    ap.add_argument("--tasks", default=str(HERE / "tasks.jsonl"), help="JSONL task file (tasks_200.jsonl for the full benchmark)")
    ap.add_argument("--checkpoint", default=None, help="append finished rows here and resume from it")
    ap.add_argument("--power", action="store_true", help="measure Apple Silicon power with macmon/powermetrics (see power.py)")
    ap.add_argument("--baseline-s", type=float, default=60.0, help="idle baseline length for --power")
    ap.add_argument("--hardware", default=None, help="JSON from scripts/hardware_profile.py to store with the results")
    a = ap.parse_args()
    task_list = [json.loads(line) for line in Path(a.tasks).read_text().splitlines() if line.strip()]
    if a.backend == "llamacpp":
        files = dict(x.split("=", 1) for x in a.gguf)
        be, models = LlamaCpp(files), list(files)
    elif a.backend == "ollama":
        be, models = Ollama(), a.models
    else:
        sys.path.insert(0, str(HERE.parent))
        be, models = LiteLLMBackend(), a.models
    meter = None
    if a.power:
        sys.path.insert(0, str(HERE))
        from power import PowerMeter
        print(f"Measuring idle baseline for {a.baseline_s:.0f} s; keep the computer idle...")
        meter = PowerMeter(baseline_s=a.baseline_s)
        print(meter.method)
    res = run(be, models, a.trials, a.temperature, tasks=task_list, checkpoint=Path(a.checkpoint) if a.checkpoint else None, meter=meter)
    res["task_file"] = Path(a.tasks).name
    if a.hardware:
        res["hardware"] = json.loads(Path(a.hardware).read_text())
    Path(a.out).write_text(json.dumps(res, indent=1))
    write_report(res, HERE.parent / "BENCHMARK_RESULTS_RUN.md")
    print(f"Wrote {a.out}")
