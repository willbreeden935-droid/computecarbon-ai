"""Embed the coefficient tables from the extension bundle into the Open WebUI filter (self-contained plugin)."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
b = json.loads((ROOT / "extension" / "src" / "data" / "bundle.json").read_text())
d = b["duke"]
data = {"version": b["version"], "calc_version": b["calc_version"], "prefill_ratio": {k: b["prefill_ratio"][k] for k in ("low", "central", "high")},
        "grid": {"low": b["grid"]["low"], "high": b["grid"]["high"]},
        "us_grid_kg_per_kwh": d["us_grid_kg_per_kwh"], "nc_grid_kg_per_kwh": d["nc_grid_kg_per_kwh"],
        "models": [{k: m[k] for k in ("match", "label", "energy_kwh", "water_l")} for m in d["models"]], "size_table": d["size_table"]}
p = ROOT / "integrations" / "openwebui" / "computecarbon_filter.py"
s = p.read_text()
block = "DATA: dict = " + json.dumps(data, indent=1) + "\n"
s = re.sub(r"(# ---- BEGIN GENERATED DATA[^\n]*\n).*?(# ---- END GENERATED DATA ----)", lambda m: m.group(1) + block + m.group(2), s, flags=re.S)
p.write_text(s)
print("filter data", data["version"], len(data["models"]), "models")
