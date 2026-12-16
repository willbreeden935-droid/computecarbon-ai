"""Build the 200-task benchmark (benchmarks/tasks_200.jsonl), 20 tasks in each of 10 categories.

The 30 hand-written tasks in tasks.jsonl are kept unchanged. The other 170 are generated
from templates with a fixed random seed, so every answer is correct by construction
(computed in code, never typed by hand) and the file is reproducible:

    python benchmarks/generate_tasks.py      # same output every time (seed 2026)

Graders are deterministic (number, label, regex, contains_all, json, python_tests);
no model grades another model.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = random.Random(2026)
PER_CAT = 20
SITES = ["Durham", "Raleigh", "Toledo", "Fresno", "Austin", "Denver", "Tacoma", "Omaha", "Reno", "Tulsa", "Boise", "Akron",
         "Dayton", "Madison", "Spokane", "Lubbock", "Peoria", "Savannah", "Wichita", "Provo"]
PEOPLE = ["procurement team", "CFO", "facilities manager", "sustainability lead", "IT director", "board chair"]


def num(v, nd=2):
    return round(v, nd)


def g_math(i):
    k = i % 4
    if k == 0:
        a, b, c = R.randint(11, 49), R.randint(11, 49), R.randint(2, 9) * 12
        return f"Compute ({a} * {b}) - {c} / 12. Reply with only the number.", a * b - c / 12, 0.01
    if k == 1:
        w, s = R.choice([250, 400, 700, 1000, 1200]), R.choice([30, 45, 90, 120, 300])
        return f"A server draws {w} W for {s} seconds. How many watt-hours is that? Reply with only the number, rounded to two decimals.", num(w * s / 3600), 0.01
    if k == 2:
        base, pct = R.randint(200, 900), R.choice([5, 8, 12, 15, 20, 25])
        return f"What is {pct}% of {base}? Reply with only the number.", base * pct / 100, 0.01
    mwh = R.randint(2, 90) * 100
    return f"Convert {mwh:,} MWh to GWh. Reply with only the number.", mwh / 1000, 0.001


def g_sust(i):
    k = i % 4
    if k == 0:
        kwh, f = R.randint(5, 90) * 100_000, R.choice([0.12, 0.25, 0.31, 0.384, 0.45, 0.52])
        return ("number", f"Scope 2 location-based emissions: a site used {kwh:,} kWh on a grid emitting {f} kg CO2e per kWh. "
                "What are the emissions in tonnes CO2e? Reply with only the number, rounded to one decimal.", num(kwh * f / 1000, 1), 0.06)
    if k == 1:
        it = R.choice([1.0, 1.2, 2.0, 2.5, 4.0])
        p = R.choice([1.1, 1.15, 1.2, 1.25, 1.4, 1.5])
        tot = num(it * p, 3)
        return ("number", f"A data center used {tot} GWh in total, of which {it} GWh went to IT equipment. What is its PUE? Reply with only the number to two decimals.", p, 0.006)
    if k == 2:
        mwh, w = R.randint(10, 200) * 10, R.choice([0.2, 0.5, 1.1, 1.8])
        return ("number", f"A data center's IT load used {mwh:,} MWh and its WUE is {w} liters per kWh of IT energy. How many liters of water is that? Reply with only the number.", mwh * 1000 * w, 0.5)
    lab, src = R.choice([("Scope 1", "natural gas burned in the company's own boilers"), ("Scope 1", "diesel used by company-owned delivery trucks"),
                         ("Scope 2", "electricity purchased from the utility for the head office"), ("Scope 2", "purchased steam used to heat the plant"),
                         ("Scope 3", "employees commuting to work in their own cars"), ("Scope 3", "goods bought from suppliers"),
                         ("Scope 3", "business travel on commercial airlines")])
    return ("label", f"Under the GHG Protocol, which scope covers emissions from {src}? Reply with only one of: Scope 1, Scope 2, Scope 3.", lab, ["Scope 1", "Scope 2", "Scope 3"])


def g_fin(i):
    k = i % 4
    if k == 0:
        rev = R.randint(20, 90)
        cost = R.randint(10, rev - 2)
        return f"Revenue was ${rev}M and operating costs were ${cost}M. What is the operating margin in percent? Reply with only the number to one decimal.", num((rev - cost) / rev * 100, 1), 0.06
    if k == 1:
        a, b = R.randint(40, 120), R.randint(40, 140)
        return f"Sales grew from ${a}M to ${b}M. What is the percentage change? Reply with only the number to one decimal.", num((b - a) / a * 100, 1), 0.06
    if k == 2:
        c, s = R.choice([60, 90, 120, 150, 240]) * 1000, R.choice([12, 15, 20, 24, 30]) * 1000
        return f"An LED retrofit costs ${c:,} and saves ${s:,} per year. What is the simple payback in years? Reply with only the number to two decimals.", num(c / s, 2), 0.006
    gain, cost = R.randint(110, 300) * 1000, R.randint(80, 100) * 1000
    return f"A project cost ${cost:,} and returned ${gain:,}. What is the ROI in percent, (return - cost) / cost x 100? Reply with only the number to one decimal.", num((gain - cost) / cost * 100, 1), 0.06


def g_extract(i):
    site, year, t = R.choice(SITES), R.randint(2019, 2026), R.randint(100, 9000)
    if i % 2:
        return (f"Extract the site, year and emissions_t as JSON with exactly those keys. Reply with only the JSON. Text: "
                f"'In {year}, the {site} plant reported {t:,} tonnes of CO2e.'", {"site": site, "year": year, "emissions_t": t})
    kwh = R.randint(10, 900) * 1000
    return (f"Extract the facility and kwh as JSON with exactly those keys (kwh as a number). Reply with only the JSON. Text: "
            f"'Meter readings show the {site} warehouse consumed {kwh:,} kWh last quarter.'", {"facility": site, "kwh": kwh})


CLS = {"billing": ["I was charged twice for my {m} invoice.", "Can I get a refund for the {m} payment?", "My credit card was billed the wrong amount in {m}.",
                   "Please send a corrected receipt for {m}."],
       "technical": ["The API returns a 500 error when I upload a file.", "The dashboard will not load after I log in.", "Exports time out after 30 seconds.",
                     "Single sign-on fails with an invalid token message."],
       "sales": ["Do you offer volume discounts for 500 seats?", "Can we schedule a demo for our team next week?", "What does the enterprise plan include?",
                 "We would like a quote for a three-year contract."]}
SENT = {"positive": ["The new reporting tool saved us hours, thank you!", "Great support, the issue was fixed within minutes.", "We love the new carbon dashboard."],
        "negative": ["The update broke our exports and nobody has replied.", "Terrible experience, the invoice is still wrong.", "The tool keeps crashing and we lost data."]}


def g_cls(i):
    if i % 3 == 2:
        lab = R.choice(list(SENT))
        return f"Is the sentiment of this review positive or negative? Reply with one word. Review: '{R.choice(SENT[lab])}'", lab, list(SENT)
    lab = R.choice(list(CLS))
    msg = R.choice(CLS[lab]).format(m=R.choice(["January", "March", "June", "October"]))
    return f"Classify this customer message as billing, technical or sales. Reply with one word. Message: '{msg}'", lab, list(CLS)


def g_qa(i):
    names = R.sample(SITES, 3)
    vals = R.sample(range(300, 3000, 7), 3)
    hi = i % 2 == 0
    target = names[vals.index(max(vals) if hi else min(vals))]
    ctx = " ".join(f"The {n} site emitted {v:,} t CO2e in 2025." for n, v in zip(names, vals))
    q = "the most" if hi else "the least"
    return f"Context: '{ctx}' Question: Which site emitted {q}? Reply with only the site name.", rf"(?i)^\W*(the\s+)?{target}(\s+site)?\W*$"


def g_sum(i):
    if i % 2:
        a, b = R.sample(SITES, 2)
        return (f"List the two facilities mentioned, comma-separated, nothing else: 'Energy audits were completed at the {a} plant and the {b} "
                f"distribution center in Q{R.randint(1, 4)}.'", [a, b], 10)
    risk = R.choice([("interconnection", "the interconnection queue delay could push commercial operation back two years"),
                     ("permitting", "permitting for the transmission line may take longer than planned"),
                     ("supply", "the supply of transformers is constrained and lead times are rising"),
                     ("price", "the power price could fall below our contracted strike price")])
    return (f"Give the single main risk in this memo in at most 12 words: 'The solar project is on budget. Construction starts in spring. "
            f"The main concern is that {risk[1]}.'", [risk[0]], 12)


CODE = [
    ("wh_to_kwh(wh)", "returns wh divided by 1000", "assert wh_to_kwh(1500) == 1.5\nassert wh_to_kwh(0) == 0"),
    ("tonnes(kg)", "returns kg divided by 1000", "assert tonnes(2500) == 2.5"),
    ("emissions_kg(kwh, factor)", "returns kwh times factor rounded to 3 decimals", "assert emissions_kg(10, 0.3844) == 3.844"),
    ("pct_change(a, b)", "returns the percentage change from a to b rounded to 1 decimal", "assert pct_change(50, 60) == 20.0\nassert pct_change(80, 60) == -25.0"),
    ("payback(cost, savings)", "returns cost/savings and raises ValueError if savings <= 0",
     "assert payback(100, 25) == 4\ntry:\n    payback(1, 0)\n    raise SystemExit(1)\nexcept ValueError:\n    pass"),
    ("water_liters(it_kwh, wue)", "returns it_kwh times wue", "assert water_liters(1000, 0.2) == 200"),
    ("facility_kwh(it_kwh, pue)", "returns it_kwh times pue and raises ValueError if pue < 1",
     "assert abs(facility_kwh(100, 1.2) - 120) < 1e-9\ntry:\n    facility_kwh(1, 0.9)\n    raise SystemExit(1)\nexcept ValueError:\n    pass"),
    ("total(values)", "returns the sum of a list of numbers, 0 for an empty list", "assert total([1, 2, 3.5]) == 6.5\nassert total([]) == 0"),
    ("largest_site(d)", "takes a dict of site->emissions and returns the site with the largest value", "assert largest_site({'a': 3, 'b': 9, 'c': 1}) == 'b'"),
    ("above(d, limit)", "takes a dict of name->value and returns a sorted list of names whose value is greater than limit",
     "assert above({'a': 5, 'b': 1, 'c': 4}, 3) == ['a', 'c']"),
    ("average(xs)", "returns the mean of a non-empty list of numbers", "assert average([2, 4, 6]) == 4"),
    ("margin_pct(revenue, cost)", "returns (revenue - cost) / revenue * 100 rounded to 1 decimal", "assert margin_pct(40, 31) == 22.5"),
    ("count_over(xs, t)", "returns how many numbers in xs are strictly greater than t", "assert count_over([1, 5, 7, 3], 4) == 2"),
    ("intensity(kg, revenue_m)", "returns kg divided by revenue_m rounded to 2 decimals", "assert intensity(1234, 10) == 123.4"),
    ("normalize(name)", "returns the string stripped of spaces at both ends and in lower case", "assert normalize('  Durham Plant ') == 'durham plant'"),
    ("scope_of(source)", "returns 'Scope 2' if source == 'electricity', 'Scope 1' if source in ('gas', 'diesel'), else 'Scope 3'",
     "assert scope_of('electricity') == 'Scope 2'\nassert scope_of('gas') == 'Scope 1'\nassert scope_of('travel') == 'Scope 3'"),
    ("annual(monthly)", "takes a list of 12 monthly values and returns their sum", "assert annual([1] * 12) == 12"),
]


def g_code(i):
    sig, what, tests = CODE[i % len(CODE)]
    return f"Write a Python function named {sig} that {what}. Reply with only the code in a ```python block.", tests


def g_write(i):
    who, site = R.choice(PEOPLE), R.choice(SITES)
    words = R.choice([["Scope 2", "Q3"], ["energy audit", site], ["renewable", "2027"], ["water", site], ["budget", "carbon"]])
    return (f"Write a two-sentence email to the {who} about the {site} site. Include the words '{words[0]}' and '{words[1]}'. Keep it under 80 words.",
            words, 80)


def g_agent(i):
    site = R.choice(SITES)
    if i % 2:
        kwh, f = R.randint(20, 200) * 1000, R.choice([0.21, 0.38, 0.45, 0.52, 0.61])
        steps = [f"Extract the electricity use in kWh and the grid factor in kg CO2e per kWh from this text as JSON with keys kwh and factor. Reply with only the JSON. "
                 f"Text: 'The {site} office used {kwh:,} kWh last year on a grid emitting {f} kg CO2e per kWh.'",
                 "Using this JSON, compute kwh times factor and convert kilograms to tonnes. Reply with only the number of tonnes. JSON: {prev}"]
        return steps, num(kwh * f / 1000, 2), 0.05
    c, s = R.choice([40, 75, 90, 120]) * 1000, R.choice([8, 10, 15, 18, 20]) * 1000
    steps = [f"Extract the upfront cost in dollars and the yearly savings in dollars as JSON with keys cost and savings. Reply with only the JSON. "
             f"Text: 'The {site} heat pump project costs ${c:,} up front and cuts gas bills by ${s:,} per year.'",
             "Using this JSON, compute the simple payback in years as cost divided by savings. Reply with only the number. JSON: {prev}"]
    return steps, num(c / s, 2), 0.01


TT = {"math": "math", "sustainability": "environment", "finance": "finance", "extraction": "spreadsheet", "classification": "email",
      "qa": "rag", "summarization": "summarize", "coding": "coding", "writing": "email", "agent": "environment"}


def make(cat: str, i: int) -> dict:
    base = {"id": f"g-{cat[:5]}-{i:02d}", "task_type": TT[cat], "category": cat, "source": "generated (seed 2026)"}
    if cat == "math":
        p, a, tol = g_math(i)
        return {**base, "prompt": p, "grader": "number", "answer": a, "tol": tol}
    if cat == "sustainability":
        kind, p, a, x = g_sust(i)
        return {**base, "prompt": p, "grader": kind, "answer": a, **({"tol": x} if kind == "number" else {"choices": x})}
    if cat == "finance":
        p, a, tol = g_fin(i)
        return {**base, "prompt": p, "grader": "number", "answer": a, "tol": tol}
    if cat == "extraction":
        p, a = g_extract(i)
        return {**base, "prompt": p, "grader": "json", "answer": a}
    if cat == "classification":
        p, a, ch = g_cls(i)
        return {**base, "prompt": p, "grader": "label", "answer": a, "choices": ch}
    if cat == "qa":
        p, a = g_qa(i)
        return {**base, "prompt": p, "grader": "regex", "answer": a}
    if cat == "summarization":
        p, a, mw = g_sum(i)
        return {**base, "prompt": p, "grader": "contains_all", "answer": a, "max_words": mw}
    if cat == "coding":
        p, tests = g_code(i)
        return {**base, "prompt": p, "grader": "python_tests", "answer": tests}
    if cat == "writing":
        p, a, mw = g_write(i)
        return {**base, "prompt": p, "grader": "contains_all", "answer": a, "max_words": mw}
    steps, a, tol = g_agent(i)
    return {**base, "steps": steps, "prompt": "(two-step workflow)", "grader": "number", "answer": a, "tol": tol}


def main():
    hand = [json.loads(line) for line in (HERE / "tasks.jsonl").read_text().splitlines() if line.strip()]
    for t in hand:
        t.setdefault("category", t["task_type"])
        t["source"] = "hand-written"
    out = list(hand)
    for cat in TT:
        have = sum(1 for t in hand if t["category"] == cat)
        out += [make(cat, i) for i in range(PER_CAT - have)]
    assert len(out) == 200, len(out)
    assert len({t["id"] for t in out}) == 200
    (HERE / "tasks_200.jsonl").write_text("\n".join(json.dumps(t, ensure_ascii=False) for t in out) + "\n")
    print("wrote benchmarks/tasks_200.jsonl", len(out))


if __name__ == "__main__":
    main()
