"""Record this computer's hardware, OS and memory, and suggest local models that fit.

    python scripts/hardware_profile.py > hardware.json

Works on macOS (sysctl, system_profiler) and Linux (/proc). Nothing is sent anywhere.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:
        return ""


# Ollama tags by family; size_gb is the approximate download for the default 4-bit build
CANDIDATES = [
    ("qwen3:0.6b", "Qwen", 0.6, 0.5), ("gemma3:1b", "Gemma", 1.0, 0.8), ("llama3.2:1b", "Llama", 1.2, 1.3),
    ("qwen3:1.7b", "Qwen", 1.7, 1.4), ("llama3.2:3b", "Llama", 3.2, 2.0), ("qwen3:4b", "Qwen", 4.0, 2.5),
    ("gemma3:4b", "Gemma", 4.3, 3.3), ("mistral:7b", "Mistral", 7.2, 4.4), ("qwen3:8b", "Qwen", 8.2, 5.2),
    ("llama3.1:8b", "Llama", 8.0, 4.9), ("gemma3:12b", "Gemma", 12.0, 8.1), ("qwen3:14b", "Qwen", 14.8, 9.3),
    ("mistral-small:24b", "Mistral", 24.0, 14.0), ("gemma3:27b", "Gemma", 27.0, 17.0), ("qwen3:32b", "Qwen", 32.8, 20.0),
]


def suggest(mem_gb: float) -> list[dict]:
    """A Qwen size ladder (same family, several sizes) plus one Gemma, Llama and Mistral model.

    Keeps each model's weights under ~50% of RAM so the OS, the context and the benchmark fit,
    and prefers models of 8B or less so a full 200-task pass stays within an hour or two."""
    fit = [c for c in CANDIDATES if c[3] <= 0.5 * mem_gb]
    qwen = [c for c in fit if c[1] == "Qwen" and c[2] <= 14.8]
    ladder = sorted({qwen[0], qwen[len(qwen) // 2], qwen[-1]}, key=lambda c: c[2]) if qwen else []
    others = []
    for fam in ("Gemma", "Llama", "Mistral"):
        xs = [c for c in fit if c[1] == fam and c[2] <= 8.5]
        if xs:
            others.append(xs[-1])
    return [{"tag": t, "family": f, "params_b": p, "download_gb": g} for t, f, p, g in sorted(ladder + others, key=lambda c: c[2])]


def profile() -> dict:
    sysname = platform.system()
    d = {"os": f"{sysname} {platform.release()}", "machine": platform.machine(), "python": platform.python_version(),
         "cpu_count": os.cpu_count()}
    if sysname == "Darwin":
        d["os"] = f"macOS {platform.mac_ver()[0]}"
        d["chip"] = _run(["sysctl", "-n", "machdep.cpu.brand_string"])
        d["memory_gb"] = round(int(_run(["sysctl", "-n", "hw.memsize"]) or 0) / 2**30, 1)
        d["perf_cores"] = _run(["sysctl", "-n", "hw.perflevel0.physicalcpu"])
        d["eff_cores"] = _run(["sysctl", "-n", "hw.perflevel1.physicalcpu"])
        hw = _run(["system_profiler", "SPHardwareDataType", "-json"])
        try:
            h = json.loads(hw)["SPHardwareDataType"][0]
            d["model"] = h.get("machine_model") or h.get("machine_name")
            d["gpu_cores"] = None
            disp = json.loads(_run(["system_profiler", "SPDisplaysDataType", "-json"]) or "{}").get("SPDisplaysDataType", [{}])[0]
            d["gpu_cores"] = disp.get("sppci_cores")
        except Exception:
            pass
        d["power_tools"] = {"macmon": bool(shutil.which("macmon")), "powermetrics": bool(shutil.which("powermetrics")),
                            "sudo_without_password": subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0}
        batt = _run(["pmset", "-g", "batt"])
        d["on_ac_power"] = "AC Power" in batt
    else:
        try:
            mem = open("/proc/meminfo").read().split("\n")[0].split()[1]
            d["memory_gb"] = round(int(mem) / 2**20, 1)
        except Exception:
            d["memory_gb"] = None
        if os.path.exists("/proc/cpuinfo"):
            d["chip"] = next((ln.split(":", 1)[1].strip() for ln in open("/proc/cpuinfo") if ln.startswith("model name")), platform.processor())
        else:
            d["chip"] = platform.processor()
        d["power_tools"] = {"rapl": os.path.exists("/sys/class/powercap/intel-rapl"), "nvidia_smi": bool(shutil.which("nvidia-smi"))}
    d["ollama"] = _run(["ollama", "--version"]) or None
    d["suggested_models"] = suggest(d.get("memory_gb") or 8)
    return d


if __name__ == "__main__":
    print(json.dumps(profile(), indent=1))
