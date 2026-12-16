"""The 200-task benchmark: structure, answers correct by construction, coding tests solvable."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
from run_benchmark import grade  # noqa: E402

TASKS = [json.loads(line) for line in (ROOT / "benchmarks" / "tasks_200.jsonl").read_text().splitlines() if line.strip()]

REF = {
    "wh_to_kwh": "def wh_to_kwh(wh):\n    return wh / 1000",
    "tonnes": "def tonnes(kg):\n    return kg / 1000",
    "emissions_kg": "def emissions_kg(kwh, factor):\n    return round(kwh * factor, 3)",
    "pct_change": "def pct_change(a, b):\n    return round((b - a) / a * 100, 1)",
    "payback": "def payback(cost, savings):\n    if savings <= 0:\n        raise ValueError\n    return cost / savings",
    "water_liters": "def water_liters(it_kwh, wue):\n    return it_kwh * wue",
    "facility_kwh": "def facility_kwh(it_kwh, pue):\n    if pue < 1:\n        raise ValueError\n    return it_kwh * pue",
    "total": "def total(values):\n    return sum(values)",
    "largest_site": "def largest_site(d):\n    return max(d, key=d.get)",
    "above": "def above(d, limit):\n    return sorted(k for k, v in d.items() if v > limit)",
    "average": "def average(xs):\n    return sum(xs) / len(xs)",
    "margin_pct": "def margin_pct(revenue, cost):\n    return round((revenue - cost) / revenue * 100, 1)",
    "count_over": "def count_over(xs, t):\n    return sum(1 for x in xs if x > t)",
    "intensity": "def intensity(kg, revenue_m):\n    return round(kg / revenue_m, 2)",
    "normalize": "def normalize(name):\n    return name.strip().lower()",
    "scope_of": "def scope_of(source):\n    return 'Scope 2' if source == 'electricity' else 'Scope 1' if source in ('gas', 'diesel') else 'Scope 3'",
    "annual": "def annual(monthly):\n    return sum(monthly)",
    "kwh_to_co2": "def kwh_to_co2(kwh, factor):\n    return round(kwh * factor, 3)",
    "pue": "def pue(total, it):\n    if it <= 0:\n        raise ValueError\n    return total / it",
    "high_regions": "def high_regions(d, limit):\n    return sorted(k for k, v in d.items() if v > limit)",
}


def test_200_tasks_10_categories():
    cats = {}
    for t in TASKS:
        cats[t["category"]] = cats.get(t["category"], 0) + 1
    assert len(TASKS) == 200 and len(cats) == 10 and set(cats.values()) == {20}
    assert len({t["id"] for t in TASKS}) == 200


def test_generated_file_is_reproducible(tmp_path):
    before = (ROOT / "benchmarks" / "tasks_200.jsonl").read_text()
    subprocess.run([sys.executable, str(ROOT / "benchmarks" / "generate_tasks.py")], check=True, capture_output=True)
    assert (ROOT / "benchmarks" / "tasks_200.jsonl").read_text() == before


def test_reference_answers_pass_their_graders():
    for t in TASKS:
        g = t["grader"]
        if g == "python_tests":
            name = t["prompt"].split("named ")[1].split("(")[0]
            assert name in REF, name
            assert grade(t, "```python\n" + REF[name] + "\n```") == 1.0, t["id"]
            continue
        txt = {"number": lambda: str(t["answer"]), "label": lambda: t["answer"], "json": lambda: json.dumps(t["answer"]),
               "contains_all": lambda: ", ".join(t["answer"])}.get(g)
        if txt:
            assert grade(t, txt()) == 1.0, t["id"]


def test_wrong_answers_fail():
    t = next(x for x in TASKS if x["grader"] == "number")
    assert grade(t, str(t["answer"] * 2 + 7)) == 0.0
