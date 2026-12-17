"""Measured power for local benchmarks on Apple Silicon (and a portable fallback).

Samplers, best first:
  * macmon   - `macmon pipe` reads Apple's IOReport power counters WITHOUT sudo
               (open source: https://github.com/vladkens/macmon; `brew install macmon`).
  * powermetrics - Apple's own tool; needs sudo (`sudo -n` must work, i.e. run as root or
               with a sudoers rule). Same counters.
  * CodeCarbon - fallback; on a Mac without sudo it estimates from rated power (modeled).

Measurement boundary (Apple Silicon): CPU + GPU + Neural Engine package power, as the SoC
reports it. NOT included: display, SSD, Wi-Fi, fans, power-adapter losses, memory outside
the package. So the numbers are a lower bound on wall-plug energy. A plug-in power meter
would give the full system figure.

Method:
  1. Idle baseline: sample for `baseline_s` seconds with nothing running (median watts).
  2. For each model call, integrate sampled power over the call window (trapezoid rule).
     gross = all energy in the window; incremental = gross - baseline_w x duration.
  3. If the backend reports timing (Ollama: prompt_eval_duration / eval_duration), split the
     window into prefill and decode sub-windows and integrate each. With 100-200 ms samples
     a short prefill is only a few samples, so its share is uncertain; we report it but
     label it "approximate split".
"""
from __future__ import annotations

import json
import plistlib
import shutil
import statistics
import subprocess
import threading
import time


class Sampler:
    """Background reader producing (t_monotonic, watts) samples."""

    def __init__(self, interval_ms: int = 150):
        self.interval_ms = interval_ms
        self.samples: list[tuple[float, float, dict]] = []
        self.proc = None
        self.kind = None
        self._stop = False

    # -- start one of the samplers; returns False if none works
    def start(self) -> bool:
        if shutil.which("macmon"):
            try:
                self.proc = subprocess.Popen(["macmon", "pipe", "-i", str(self.interval_ms)], stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, text=True, bufsize=1)
                self.kind = "macmon"
                threading.Thread(target=self._read_macmon, daemon=True).start()
                if self._wait_first():
                    return True
                self.stop()
            except OSError:
                pass
        if shutil.which("powermetrics") and subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0:
            self.proc = subprocess.Popen(["sudo", "-n", "powermetrics", "--samplers", "cpu_power,gpu_power,ane_power",
                                          "-i", str(self.interval_ms), "-f", "plist"], stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL)
            self.kind = "powermetrics"
            threading.Thread(target=self._read_powermetrics, daemon=True).start()
            if self._wait_first():
                return True
            self.stop()
        self.kind = None
        return False

    def _wait_first(self, timeout: float = 5.0) -> bool:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if self.samples:
                return True
            time.sleep(0.05)
        return False

    def _read_macmon(self):
        for line in self.proc.stdout:
            if self._stop:
                break
            try:
                d = json.loads(line)
            except ValueError:
                continue
            w = d.get("all_power")
            if w is None:
                w = sum(d.get(k) or 0 for k in ("cpu_power", "gpu_power", "ane_power"))
            self.samples.append((time.monotonic(), float(w), {k: d.get(k) for k in ("cpu_power", "gpu_power", "ane_power", "sys_power")}))

    def _read_powermetrics(self):
        buf = b""
        while not self._stop:
            chunk = self.proc.stdout.read1(65536) if hasattr(self.proc.stdout, "read1") else self.proc.stdout.read(4096)
            if not chunk:
                break
            buf += chunk
            while b"\x00" in buf:  # powermetrics separates plist samples with NUL
                doc, buf = buf.split(b"\x00", 1)
                try:
                    p = plistlib.loads(doc.strip())
                except Exception:
                    continue
                proc = p.get("processor", {})
                mw = proc.get("combined_power")
                if mw is None:
                    mw = sum(proc.get(k) or 0 for k in ("cpu_power", "gpu_power", "ane_power"))
                self.samples.append((time.monotonic(), float(mw) / 1000.0,
                                     {k: (proc.get(k) or 0) / 1000.0 for k in ("cpu_power", "gpu_power", "ane_power")}))

    def stop(self):
        self._stop = True
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except Exception:
                self.proc.kill()

    # -- analysis
    def energy_j(self, t0: float, t1: float) -> tuple[float, int]:
        """Trapezoid integral of watts over [t0, t1]; returns (joules, samples used)."""
        pts = [(t, w) for t, w, _ in self.samples if t0 <= t <= t1]
        before = [(t, w) for t, w, _ in self.samples if t < t0][-1:]
        after = [(t, w) for t, w, _ in self.samples if t > t1][:1]
        pts = before + pts + after
        if len(pts) < 2:
            return 0.0, len(pts)
        j = 0.0
        for (ta, wa), (tb, wb) in zip(pts, pts[1:]):
            a, b = max(ta, t0), min(tb, t1)
            if b > a:
                # linear interpolation inside the segment
                def at(t, ta=ta, tb=tb, wa=wa, wb=wb):
                    return wa + (wb - wa) * (t - ta) / (tb - ta)
                j += (at(a) + at(b)) / 2 * (b - a)
        return j, len(pts)

    def median_w(self, t0: float, t1: float) -> float | None:
        w = [w for t, w, _ in self.samples if t0 <= t <= t1]
        return statistics.median(w) if w else None


class PowerMeter:
    """Drop-in for run_benchmark.Meter that measures SoC power and subtracts an idle baseline."""

    def __init__(self, baseline_s: float = 60.0, interval_ms: int = 150):
        self.sampler = Sampler(interval_ms)
        self.ok = self.sampler.start()
        self.baseline_w = None
        self.baseline_spread = None
        if not self.ok:
            self.method = "unavailable (install macmon, or run with sudo for powermetrics)"
            return
        t0 = time.monotonic()
        time.sleep(baseline_s)
        t1 = time.monotonic()
        ws = sorted(w for t, w, _ in self.sampler.samples if t0 <= t <= t1)
        self.baseline_w = statistics.median(ws)
        self.baseline_spread = [ws[int(0.1 * (len(ws) - 1))], ws[int(0.9 * (len(ws) - 1))]]
        self.method = (f"measured ({self.sampler.kind}, Apple Silicon CPU+GPU+ANE package power, "
                       f"{interval_ms} ms samples; idle baseline {self.baseline_w:.2f} W subtracted)")
        self.boundary = "SoC package (CPU+GPU+ANE). Excludes display, SSD, networking, fans, adapter losses."

    def run(self, key, fn):
        t0 = time.monotonic()
        out = fn()
        t1 = time.monotonic()
        time.sleep(self.sampler.interval_ms / 1000 * 1.5)  # let the sample after t1 arrive
        sec = t1 - t0
        if not self.ok:
            return out, None, sec
        gross_j, n = self.sampler.energy_j(t0, t1)
        inc_j = max(0.0, gross_j - self.baseline_w * sec)
        e = {"kwh_gross": gross_j / 3.6e6, "baseline_w": self.baseline_w, "power_samples": n}
        pe, ev = out.get("prefill_s"), out.get("decode_s")
        if pe is not None and ev is not None and pe + ev <= sec + 0.05:
            d0 = t1 - ev
            p0 = d0 - pe
            pj, _ = self.sampler.energy_j(p0, d0)
            dj, _ = self.sampler.energy_j(d0, t1)
            e["kwh_prefill"] = max(0.0, pj - self.baseline_w * pe) / 3.6e6
            e["kwh_decode"] = max(0.0, dj - self.baseline_w * ev) / 3.6e6
        out["_energy"] = e
        return out, inc_j / 3.6e6, sec

    def close(self):
        self.sampler.stop()

    def describe(self) -> dict:
        return {"method": self.method, "sampler": self.sampler.kind, "baseline_w": self.baseline_w,
                "baseline_p10_p90_w": self.baseline_spread, "interval_ms": self.sampler.interval_ms,
                "boundary": getattr(self, "boundary", None)}
