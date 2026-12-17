# ComputeCarbon 2.0 audit and plan (2026-12-17)

## What already works (kept)
- Website (GitHub Pages, PWA): task estimator, "Calculate what I already used", Trace, Compare, Savings, Credits, Workflows, Regions (EIA-930, eGRID, Open Grid Emissions, Ember, NESO), Research (200-task benchmark, held-out routing, measured Apple M1 energy), DukeGPT module, Method (uncertainty, emission-factor types).
- Python engine: EcoLogits 0.12 energy per request, Pint calculations with PUE applied once, onsite vs generation water, evidence levels L1–L4 (`attribution.py`), PUE/WUE observations (`data/infra/`), Bedrock CloudTrail `inferenceRegion` parser (`bedrock.py`, fixture-tested only), routing API, enterprise CSV analysis, daily data refresh.
- Hardcoded or demonstration data: catalog prices (checked 2026-12-13), capability tiers (assumed), DukeGPT example file (synthetic, labeled), homepage animation (decorative, labeled).

## Gaps against the 2.0 brief
| Area | State before | Now |
|---|---|---|
| Browser extension | none | **v0.1 built** (ChatGPT, Claude), tested on fixture pages |
| Personal footprint | website-only, manual input | **extension dashboard**: local IndexedDB, periods, by service/model/task, export, delete, pause |
| Shared engine | Python + inline website JS | **TypeScript engine** + versioned public bundle (`docs/bundle/v1.json`) generated from the Python data |
| Location hierarchy | 4 levels | brief's 5 levels used in the extension; L1–L4 kept in Python (map: L1→2, L2→3, L3→4, L4→5; level 1 "verified facility" is never reached today) |
| PUE/WUE disclosures | AWS (20 regions, transcribed), Google/Microsoft partial | unchanged this phase (next) |
| Bedrock experiment | parser + fixtures | unchanged; needs AWS credentials and owner approval for charges |
| Visualization (React Flow / MapLibre) | static Trace map | next phase |
| Clean Energy AI | grid signals API, Regions page | next phase |
| Recommendation before sending | website router | extension shows a scenario on the dashboard only; pre-send suggestions next |
| Competitive matrix | COMPETITIVE_ANALYSIS.md (2026-12-12) | needs a refresh with browser-extension competitors (next) |

## Priorities (free first)
1. Extension v0.1 for ChatGPT and Claude, local history, evidence and limitations. **Done.**
2. Real-world adapter check on live chatgpt.com and claude.ai (needs the owner's signed-in browser; cannot be done from the build container).
3. Data center intelligence database: Google and Microsoft PUE/WUE pages, AWS CSV (blocked from the container; use GitHub Actions like the grid data).
4. AI-to-environment diagram and Clean Energy AI page.
5. Pre-send recommendations in the extension (local classifier, no extra AI call).
6. Gemini, Copilot, Perplexity, DeepSeek adapters.
7. Optional sync account (Supabase free tier) only after the owner approves.

## Implemented, estimated, simulated, blocked
| Capability | Status |
|---|---|
| Meter on chatgpt.com / claude.ai | implemented; tested on local copies of the page structure, not yet on live accounts |
| Visible-text tokens, ChatGPT | browser-observed (OpenAI o200k tokenizer, exact for visible text) |
| Visible-text tokens, Claude | modeled (Anthropic tokenizer not public; measured chars/token with range) |
| Hidden system prompt, reasoning, tool calls | assumed ranges, disclosed on every estimate |
| Electricity, carbon, water | modeled (EcoLogits 0.12), ranges |
| Processing location for ChatGPT/Claude | unavailable (Level 5, never guessed) |
| Interactive meter on the website | simulation, labeled |
| Cross-device sync | not built (needs an account backend; owner approval) |
| Native apps, phone apps, Claude Code, API use | not tracked by the extension (browser only) |
| Bedrock verified region | built against fixtures; blocked on AWS credentials and approval for charges |
