# DukeGPT environmental footprint: technical proposal for a Duke OIT pilot

Status: draft for discussion. Nothing in this document has been sent to Duke, and no Duke system has been changed.
Prepared by a Duke MEM student with the ComputeCarbon open-source project (MIT licence).

## 1. The question

How much electricity, carbon and water does DukeGPT use per answer, per completed task and per year, and which
choices (model, hosting, timing) would reduce it without lowering the quality people need?

Today nobody outside OIT can answer this, because the facts that drive the result are not public. ComputeCarbon
already gives a **modeled** estimate with honest ranges. A pilot with OIT would replace the biggest assumptions with
**measured** or **provider-reported** data.

## 2. What is public today (verified)

| Fact | Source |
|---|---|
| DukeGPT is a secure, university-managed platform to explore and compare AI models | https://oit.duke.edu/service/dukegpt/ |
| It combines on-premises open-source models with cloud-based foundation models | https://oit.duke.edu/service/dukegpt/ |
| Use is capped at $1 per user per day; uploads under 10 MB; not for protected health information | https://oit.duke.edu/service/dukegpt/ |
| Announced for availability in early June 2025 | https://today.duke.edu/2025/05/duke-expands-suite-secure-duke-managed-ai-services-openai |
| The DukeGPT web app is Open WebUI (observed page structure) at chat.ai.duke.edu | page structure; confirmed against a local Open WebUI 0.14 |
| Duke AI Gateway keys are issued at dashboard.ai.duke.edu; the API base is litellm.oit.duke.edu/v1 (LiteLLM) | URLs supplied by the project owner; not tested from outside Duke |

## 3. What is not public (needed), and what each item changes

| # | Data item | Why it matters | Without it, ComputeCarbon assumes |
|---|---|---|---|
| 1 | Model list, versions, parameter counts | Energy per token scales mostly with active parameters | Size from the model name; otherwise a wide range (■ assumed) |
| 2 | Which models run on Duke hardware vs which cloud | Decides the grid, PUE and water method | Unknown (Level 5) |
| 3 | Cloud provider and **region** per cloud model (e.g. Azure OpenAI deployment region, data-zone vs global deployment) | Grid carbon differs more than 10x between regions | Global grid range 0.035 to 0.70 kg CO2e/kWh |
| 4 | On-premises hardware: GPU model and count, server model, serving stack (e.g. vLLM), batch sizes | Converts tokens to measured joules | EcoLogits method from parameter count |
| 5 | Energy telemetry for the inference servers: GPU power (NVIDIA DCGM / nvidia-smi), server or PDU power, 15-minute or finer | Turns modeled energy into **measured** | Modeled |
| 6 | Data center hosting the on-prem servers and its PUE (annual and monthly) | Facility overhead | PUE 1.1 to 1.8 (assumed) |
| 7 | Water: cooling type and WUE for that facility | Water per answer | "Not available" (never zero) |
| 8 | Electricity supply: utility (e.g. Duke Energy Carolinas), any renewable contracts or RECs, location-based and market-based factors | Location vs market-based carbon | NC eGRID 2023 average as the central value (assumed) |
| 9 | Anonymized usage: per request or hourly aggregates of model, input/output/cached/reasoning tokens, latency, success/failure | Totals and per-task results | Only what a user's own browser sees |
| 10 | Gateway configuration: LiteLLM model list with deployment names and api_base (no keys) | Maps a model name to its host | Configuration hints only, unverified |

## 4. Three integration pathways (built and tested)

1. **Browser meter (individual users).** The ComputeCarbon Chrome extension (v0.2) supports chat.ai.duke.edu. It reads only
   the page: the model name Open WebUI shows and the token usage Open WebUI already reports for each answer. No
   credentials, cookies or session tokens are read; no prompt or answer text is stored. Tested on a real Open WebUI
   0.14 run locally (not Duke's) and on a fixture in CI.
2. **AI Gateway connector (API users and OIT).** `computecarbon/duke_gateway.py` lists the gateway's models (free),
   reads model configuration and key budget if the key is allowed to, compares modeled footprints without any request,
   and turns reported usage into receipts. Billed requests are refused unless the account owner turns charges on.
   The key is read from an environment variable on the backend only. Tested with a mocked gateway; not yet run
   against Duke's gateway (no key used).
3. **Open WebUI filter function (OIT, all users at once).** `integrations/openwebui/computecarbon_filter.py` is a
   single self-contained file. After each answer it shows a one-line environmental receipt from the usage Open WebUI
   reports. It makes no network calls and stores nothing. Administrators can enter the real grid factor and model
   sizes in its settings. Tested on a separate local Open WebUI only; **it has not been installed on DukeGPT**.

## 5. Proposed pilot (8 weeks, no cost to Duke beyond staff time)

| Week | Step | Who |
|---|---|---|
| 0 | Agree scope; confirm whether an IRB determination or data use agreement is needed (usage data is about people's activity, even when anonymized) | OIT, student, faculty advisor |
| 1 | OIT shares items 1 to 3 and 10 (no personal data) | OIT |
| 2 | Install the filter on a **staging** Open WebUI, with the real model sizes and grid entered | OIT |
| 3 to 4 | Collect GPU power telemetry (DCGM, 1 s to 15 min) for on-prem models during a fixed benchmark set (ComputeCarbon's 200 tasks), plus normal traffic | OIT |
| 4 | Validate: compare modeled vs measured energy per token, by model (method in section 6) | student |
| 5 to 6 | Anonymized hourly usage aggregates (item 9), no user identifiers, no text | OIT |
| 7 | Results: per-model energy per token, per completed task, yearly totals, savings scenarios, confidence | student |
| 8 | Report and recommendations to OIT; decide on production use of the filter | OIT |

Data protection: metadata only (model, token counts, timings, status); no prompts, answers, user names or NetIDs; data
stays on Duke systems or Duke Box; published results are aggregates only.

## 6. Validation methodology

- **Energy per token, on-prem:** measured GPU energy (integrated DCGM power over each request window, minus idle share
  allocated by tokens) vs ComputeCarbon's size-based estimate. Report the ratio per model with its spread across runs.
  No accuracy percentage will be claimed before this comparison exists.
- **Facility overhead:** apply the facility's measured PUE once, to IT energy only.
- **Cloud models:** stay **modeled** unless the provider reports energy. Region-level carbon replaces the global range
  once OIT confirms the deployment region. A region is not a building and will not be described as one.
- **Tokens:** compare Open WebUI's reported usage with LiteLLM's spend logs for the same requests.
- **Quality:** report energy per *successfully completed task*, using the benchmark's graded results, not per prompt.
- Every number keeps a label: measured, provider-reported, modeled, assumed, unavailable.

## 7. What each pathway can and cannot know

| | Browser meter | Gateway connector | Open WebUI filter | With OIT telemetry |
|---|---|---|---|---|
| Model used | as shown on the page | yes | yes | yes |
| Token counts | provider-reported (when Open WebUI shows usage) | provider-reported | provider-reported | provider-reported |
| Hosting (on-prem/cloud) | no | configuration hint | admin-entered | verified |
| Region / facility | no (Level 5) | no | admin-entered | verified region; facility for on-prem |
| Energy | modeled | modeled | modeled | **measured** for on-prem |
| Water | modeled (cloud) / unavailable (on-prem) | same | same | from facility WUE |

## 8. Draft outreach (not sent)

These are drafts for the project owner to edit and send personally if he chooses. ComputeCarbon does not send email.

**To Duke OIT (DukeGPT service owners)**

> Subject: Student research proposal: measuring DukeGPT's energy and carbon footprint
>
> Hello, I am a Master of Environmental Management student at the Nicholas School. I have built free, open-source tools
> that estimate the electricity, carbon and water behind each DukeGPT answer using only data Open WebUI already
> reports, without storing any prompts. I would like to propose a small pilot to replace the main assumptions with
> Duke's own data (model list and hosting, GPU power telemetry for on-premises models, and anonymized usage totals).
> The proposal, code and test results are at github.com/willbreeden935-droid/computecarbon-ai. Could we find 30 minutes
> to discuss whether this is useful to OIT and what approvals it would need? Thank you.

**To Prof. Dalia Patiño-Echeverri (faculty advisor request)**

> Subject: Advising request: DukeGPT energy and emissions case study
>
> Dear Professor Patiño-Echeverri, I am an MEM student working on how much electricity and carbon AI assistants use
> per completed task. I have a working tool and a draft pilot proposal for Duke OIT to measure DukeGPT's footprint with
> real telemetry. Given your work on energy systems and emissions, would you be willing to advise on the methodology,
> especially the treatment of grid emissions factors and the validation design? I would be glad to send the proposal
> and meet at your convenience. Thank you for considering it.

## 9. Permissions and limits

- No change to Duke production systems without written authorization from OIT.
- No scraping, no private APIs, no credential or session token access.
- No paid requests without the account owner's approval; Duke's $1 per user per day cap still applies to any test.
- Research use of usage records may need IRB review; ask before collecting.
- Results will state what is measured and what is modeled.
