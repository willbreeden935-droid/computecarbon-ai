"""Power integration math for the Mac benchmark (no hardware needed)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from power import PowerMeter, Sampler  # noqa: E402


def _sampler(watts_at):
    s = Sampler(100)
    s.samples = [(t / 10, watts_at(t / 10), {}) for t in range(0, 101)]  # 0..10 s every 0.1 s
    return s


def test_constant_power_integrates_exactly():
    s = _sampler(lambda t: 5.0)
    j, n = s.energy_j(2.0, 4.0)
    assert abs(j - 10.0) < 1e-9 and n >= 2


def test_baseline_subtraction_and_prefill_decode_split():
    # 3 W idle, 13 W while busy between t=2 and t=6
    s = _sampler(lambda t: 13.0 if 2.0 <= t <= 6.0 else 3.0)
    m = PowerMeter.__new__(PowerMeter)
    m.sampler, m.ok, m.baseline_w = s, True, 3.0
    gross, _ = s.energy_j(2.0, 6.0)
    assert abs(gross - 52.0) < 0.7
    # emulate the split PowerMeter.run does with Ollama timings: 1 s prefill then 3 s decode
    pj, _ = s.energy_j(2.0, 3.0)
    dj, _ = s.energy_j(3.0, 6.0)
    assert abs((pj - 3.0 * 1) - 10.0) < 0.7 and abs((dj - 3.0 * 3) - 30.0) < 0.7
