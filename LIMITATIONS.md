# Limitations

What ComputeCarbon AI cannot tell you, and how each gap is shown on screen. Updated 2026-12-16.

## Location
- **No provider discloses the building that served a request.** The best evidence available is a cloud *region* (AWS CloudTrail `inferenceRegion`, level L1). We never name a facility.
- **Default APIs (OpenAI, Claude global, Gemini API, Mistral global) are level L4 (unknown).** We show a sensitivity range across every grid in our region table with the world average as the central value. It is not a location estimate.
- **Bedrock cross-Region profiles (L3) use an assumed candidate list.** AWS says destinations depend on the model and source Region and must be checked with `GetInferenceProfile`. Our list is the US/EU/APAC Regions in our table until that call is wired in.
- **We never infer location from your location, IP, DNS, latency or traceroute.** These do not reveal where inference runs.
- **Region-to-grid mapping is approximate.** US Regions use the eGRID 2023 *state* average (e.g. Virginia for us-east-1), not the balancing authority or the hour. Other countries use EcoLogits' national annual mix.

## Energy
- **Energy for closed models is modeled** (EcoLogits 0.12 method) from estimated parameter ranges. Ranges are wide (often 3–6x).
- **Prefill (input-token) energy is excluded**, because EcoLogits 0.12 depends on output tokens only. Long-document tasks are underestimated. Shown in every "How was this calculated?" panel.
- **Image, video and audio processing are not modeled.** The interpreter flags them.
- Validation against Google's measured 0.24 Wh median prompt shows our values span it (0.2x–18x depending on model and answer length). See VALIDATION_RESULTS.md.
- No measured GPU energy yet: the sandbox has no power counters. The Benchmark Lab's local energy is a CodeCarbon CPU estimate (modeled).

## PUE and water
- **PUE/WUE are annual or fiscal-year averages** at region, geography or campus level, not for the hour or the server that ran your task.
- **AWS publishes 20 Regions on its page** (the CSV may hold more; the sandbox could not download it). Missing Regions fall back to AWS's geography figure and say so.
- **Google publishes campus PUE but not campus WUE** in the table we imported; Google-hosted water is shown as unknown.
- **WUE definitions differ:** AWS reports water **withdrawn** per IT kWh; Microsoft reports water for humidification and cooling per IT kWh. We keep the label and never mix them silently.
- **"N/A" (no cooling water) is shown as "Not applicable", and missing data as "Unknown".** Neither is converted to zero.
- Electricity-generation water (from EcoLogits mixes) is shown separately and never added to onsite water.

## Carbon
- **Location-based only.** Market-based numbers need your supplier or residual-mix factor; renewable certificates are never netted to zero.
- Annual averages, not hourly or marginal. Hourly data needs an Electricity Maps key.
- Embodied (hardware) emissions are shown separately and are themselves modeled.

## Task interpretation
- Rule-based: keyword categories and typical token counts (assumed, 0.5x–2x range). Pasting text gives counted tokens (tiktoken o200k_base on the server; characters ÷ 4 or words × 1.3 in the browser), which still differ from each vendor's tokenizer.
- Recommendations use assumed success chances by model size class unless the Benchmark Lab has measured them. When ranges overlap we say "no clear winner".

## Not built yet (see ROADMAP.md)
Automated PDF extraction of more operators' PUE/WUE with a review queue, Electricity Maps live lookup, WRI Aqueduct water stress, Supabase deployment, OpenTelemetry/Langfuse export, enterprise mode, scheduled monitors writing immutable history to the database.

## Phase 4 limits (2026-12-17)
- EIA-930 intensities are our estimates from fuel mix and documented factors, not measured stack emissions; imports are not traced (production-based). Negative or "other" generation is flagged and carries a wide range.
- Grid data shown on the site is historical (latest hour is usually about a day old). It is never labeled live.
- Token counts are exact only when the model's own tokenizer is available; otherwise a calibrated ratio with a p10–p90 range is used and labeled estimated. Gemini uses the Gemma tokenizer as a proxy.
- The held-out experiment uses CPU energy modeled by CodeCarbon for four small local models; it does not show how frontier API models behave.
- DukeGPT: no real usage data or infrastructure details are available yet; the example file is synthetic and labeled so.
- Apple Silicon measurements (when imported) cover the SoC package (CPU+GPU+ANE), not the whole machine or a data center.
