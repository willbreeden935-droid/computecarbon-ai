# ComputeCarbon filter for Open WebUI (DukeGPT-ready)

`computecarbon_filter.py` is a single-file Open WebUI **Filter Function**. After each answer it shows a one-line
environmental receipt: modeled electricity, a carbon range and water (or "not available"), from the token usage
Open WebUI already reports. It makes no network calls and stores nothing.

Install (administrator): Admin Panel → Functions → + → paste the file → Save → enable it globally or per model.
Valves: `mode` (status / append / both), `grid_kg_per_kwh` (only if the data center's grid is known),
`model_params_b` (`model-id=70, other=8` for self-hosted models whose names lack a size). Users can hide it in their
own valves.

Testing: `tests/test_openwebui_filter.py` (unit) and `local_test.py`, which installs the filter into a **local,
disposable** Open WebUI (WEBUI_AUTH=False, stub model) and checks the receipt in the browser. `local_test.py` refuses
any host other than localhost. It has not been installed on Duke's DukeGPT; that requires Duke OIT.

Regenerate the embedded coefficients after a bundle update: `python scripts/export_openwebui_filter.py`.
