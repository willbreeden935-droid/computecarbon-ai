"""Location-aware API, version 1 (mounted at /api/v1 by computecarbon.api).

Privacy: prompt and document text sent to /tasks/analyze or /inference/run are
used in memory only.  Nothing here stores prompt text; inference records keep
IDs, token counts, latency and region evidence.
"""
from __future__ import annotations

import os
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from . import attribution, bedrock, engine, infra
from .estimator import catalog
from .router import Constraints, recommend
from .task_interpreter import TaskSpec, interpret

router = APIRouter(prefix="/api/v1", tags=["v1"])
_INFERENCES: dict[str, dict] = {}  # in-memory; Supabase inference_requests table in production


class AnalyzeIn(BaseModel):
    task: str = Field(..., max_length=4000, description="What are you using AI to accomplish?")
    prompt_text: str | None = Field(None, description="Optional; counted locally, never stored")
    document_text: str | None = None
    requests: int | None = Field(None, ge=1, le=10_000_000)
    output_tokens: int | None = Field(None, ge=1, le=2_000_000)
    quality: Literal["draft", "standard", "high", "critical"] = "standard"
    latency: Literal["batch", "normal", "interactive"] = "normal"


class EstimateIn(BaseModel):
    task: AnalyzeIn | None = None
    spec: TaskSpec | None = None
    model_id: str
    deployment: str = "default-global"
    region: str | None = None
    zone: str | None = None
    retry_rate: float = Field(0.0, ge=0, le=5)


class RecommendIn(BaseModel):
    task: AnalyzeIn
    priority: Literal["balanced", "cost", "carbon", "electricity", "water", "speed"] = "balanced"
    max_cost_usd: float | None = None
    max_seconds: float | None = None
    approved_providers: list[str] | None = None
    local_only: bool = False


class RunIn(BaseModel):
    model: str = Field(..., description="Bedrock model ID or inference profile ID")
    prompt: str = Field(..., max_length=100_000)
    source_region: str = "us-east-1"
    max_tokens: int = Field(512, ge=1, le=8192)
    task: AnalyzeIn | None = None
    catalog_model_id: str = Field("claude-sonnet-5-5", description="Catalog model used for the energy estimate")


def _spec(a: AnalyzeIn) -> TaskSpec:
    return interpret(a.task, prompt_text=a.prompt_text, document_text=a.document_text, requests=a.requests,
                     quality=a.quality, latency=a.latency, output_tokens=a.output_tokens)


@router.post("/tasks/analyze", response_model=TaskSpec)
def analyze(a: AnalyzeIn):
    return _spec(a)


@router.post("/impact/estimate")
def impact(e: EstimateIn):
    if not (e.task or e.spec):
        raise HTTPException(422, "Give either task or spec.")
    spec = e.spec or _spec(e.task)
    if e.deployment not in attribution.DEPLOYMENTS:
        raise HTTPException(422, f"Unknown deployment; choose one of {sorted(attribution.DEPLOYMENTS)}")
    try:
        r = engine.estimate(spec, e.model_id, e.deployment, region=e.region, zone=e.zone, retry_rate=e.retry_rate)
    except (KeyError, StopIteration, ValueError) as err:
        raise HTTPException(422, str(err)) from err
    return r


# electricity and water priorities use the carbon ranking for API models because, for a
# fixed location, energy, CO2e and water all scale with the same modeled energy.
_PRI = {"electricity": "carbon", "water": "carbon"}


@router.post("/models/recommend")
def recommend_models(r: RecommendIn):
    spec = _spec(r.task)
    c = Constraints(quality=r.task.quality, max_cost_usd=r.max_cost_usd, max_seconds=r.max_seconds,
                    approved_providers=r.approved_providers, local_only=r.local_only,
                    priority=_PRI.get(r.priority, r.priority))
    out = recommend(spec.category, c, input_tokens=spec.input_tokens.central, output_tokens=spec.output_tokens.central)
    out["task_spec"] = spec.model_dump()
    out["priority_note"] = ("Electricity and water rankings follow modeled energy, which for one location also orders CO2e."
                            if r.priority in _PRI else None)
    out["per_successful_task"] = "Expected values include escalation to a fallback model on failure."
    out["overlap_rule"] = "When two models' ranges overlap, neither is claimed to be better on that metric."
    return out


@router.post("/inference/run")
def inference_run(r: RunIn):
    if os.environ.get("COMPUTECARBON_ALLOW_CHARGES") != "1":
        raise HTTPException(403, "Running models costs money. The server owner must set COMPUTECARBON_ALLOW_CHARGES=1.")
    try:
        rec = bedrock.run(r.model, r.prompt, r.source_region, max_tokens=r.max_tokens, allow_charges=True)
    except bedrock.NotConfigured as e:
        raise HTTPException(503, f"Amazon Bedrock is not configured: {e}") from e
    answer = rec.pop("output_text", "")  # returned to the caller, not stored
    rec["catalog_model_id"] = r.catalog_model_id
    rec["deployment"] = "bedrock-in-region" if not rec["is_profile"] else (
        "bedrock-global-profile" if r.model.startswith("global.") else
        "bedrock-eu-profile" if r.model.startswith("eu.") else "bedrock-us-profile")
    _INFERENCES[rec["inference_id"]] = rec
    return {**rec, "output_text": answer}


def _record(inference_id: str) -> dict:
    rec = _INFERENCES.get(inference_id)
    if not rec:
        raise HTTPException(404, "Unknown inference id")
    return rec


@router.get("/inference/{inference_id}/location-evidence")
def location_evidence(inference_id: str):
    rec = _record(inference_id)
    if rec["status"] != "verified":
        try:
            rec = bedrock.verify(rec)
        except bedrock.NotConfigured as e:
            raise HTTPException(503, str(e)) from e
        _INFERENCES[inference_id] = rec
    return {k: rec.get(k) for k in ("inference_id", "request_id", "status", "source_region", "inference_region",
                                    "evidence_level", "evidence_text", "cloudtrail")}


@router.get("/inference/{inference_id}/receipt")
def inference_receipt(inference_id: str, format: Literal["json", "csv"] = "json"):
    rec = _record(inference_id)
    spec = interpret("one request", requests=1, output_tokens=rec.get("output_tokens") or 1)
    verified = rec.get("inference_region") if rec["status"] == "verified" else None
    region = rec["source_region"] if rec["deployment"] == "bedrock-in-region" else None
    res = engine.estimate(spec, rec["catalog_model_id"], rec["deployment"], region=region, cloudtrail_region=verified)
    row = engine.receipt(res, rec)
    if format == "csv":
        return Response(engine.receipt_csv([row]), media_type="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=receipt-{inference_id}.csv"})
    return {"receipt": row, "how_calculated": res["how_calculated"]}


@router.get("/models")
def models():
    return [{k: m.get(k) for k in ("id", "label", "provider", "hosting", "price_in", "price_out", "price_status",
                                   "last_verified", "pricing_basis")} for m in catalog()["models"]]


@router.get("/infrastructure/regions")
def regions():
    return infra.regions()


@router.get("/infrastructure/efficiency")
def efficiency(provider: str | None = None, metric: Literal["pue", "wue"] | None = None):
    obs = infra.observations()["observations"]
    return [o for o in obs if (provider is None or o["provider"] == provider) and (metric is None or o["metric"] == metric)]


@router.get("/infrastructure/deployments")
def deployments():
    return attribution.DEPLOYMENTS


@router.get("/carbon-intensity")
def carbon_intensity(zone: str):
    g = infra.grid_factor(zone)
    if g.get("kg_per_kwh") is None:
        raise HTTPException(404, "No grid factor for this zone")
    g["live"] = None
    g["live_note"] = ("Live/hourly data needs an Electricity Maps key (ELECTRICITYMAPS_API_KEY); annual averages shown."
                      if not os.environ.get("ELECTRICITYMAPS_API_KEY") else "Live lookup not implemented yet.")
    return g


@router.get("/sources")
def sources():
    return {"efficiency": infra.observations()["sources"],
            "energy": {"id": "ecologits-0.12", "url": "https://ecologits.ai/", "note": "LLM inference energy method (modeled)"},
            "grid": [{"id": "egrid2023", "url": "https://www.epa.gov/egrid"},
                     {"id": "ecologits-mixes", "url": "https://github.com/genai-impact/ecologits"}],
            "cloudtrail": {"url": "https://aws.amazon.com/blogs/machine-learning/unlocking-ai-flexibility-in-europe-a-guide-to-cross-region-inference-for-eu-data-processing-and-model-access/",
                           "note": "additionalEventData.inferenceRegion shows where a cross-Region request was processed"}}


@router.get("/data/freshness")
def freshness():
    obs = infra.observations()
    c = catalog()
    return {"efficiency_version": obs["version"],
            "efficiency_latest_periods": sorted({f"{o['provider']}:{o['period']}" for o in obs["observations"]}),
            "prices_checked": c.get("prices_checked"), "registry_version": c.get("registry_version"),
            "grid": "eGRID 2023 (US states), EcoLogits 0.12 country mixes"}


# ---------------------------------------------------------------- adaptive routing (phase 3)
from . import route_service  # noqa: E402
from .runs import RunStore  # noqa: E402

_STORE: RunStore | None = None


def _store() -> RunStore:
    global _STORE
    if _STORE is None:
        _STORE = RunStore(os.environ.get("COMPUTECARBON_RUNS_DB", "computecarbon_runs.db"))
    return _STORE


class RouteIn(BaseModel):
    task: str = Field(..., max_length=4000, description="What the AI should do")
    prompt: str | None = Field(None, max_length=100_000, description="Used in memory only; stored as a hash")
    quality: Literal["draft", "standard", "high", "critical"] = "standard"
    priority: Literal["balanced", "cost", "carbon", "electricity", "water", "speed"] = "balanced"
    spend_limit_usd: float = Field(0.05, gt=0, le=5)
    simulate: bool = Field(False, description="Walk the full routing path with mock replies; no model is called")


class FeedbackIn(BaseModel):
    run_id: str
    ok: bool


@router.post("/route/plan")
def route_plan(r: RouteIn):
    """Which model to start with, when to escalate, and why. Makes no model call."""
    return route_service.plan(r.task, quality=r.quality, priority=r.priority, store=_store(), prompt_text=r.prompt)


@router.post("/route/run")
def route_run(r: RouteIn):
    """Run the task: start model -> format check -> escalate if needed. Records metadata only."""
    if not r.prompt:
        raise HTTPException(422, "Give the prompt to run.")
    try:
        out = route_service.execute(r.task, r.prompt, quality=r.quality, priority=r.priority,
                                    spend_limit_usd=r.spend_limit_usd, store=_store(), simulate=r.simulate)
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    if "error" in out:
        raise HTTPException(503, out["error"])
    return out


@router.post("/route/feedback")
def route_feedback(f: FeedbackIn):
    rec = _store().feedback(f.run_id, f.ok)
    if not rec:
        raise HTTPException(404, "Unknown run id")
    return {"ok": True, "run": rec}


@router.get("/runs")
def runs(limit: int = 200):
    """Recorded run metadata (no prompt text is ever stored)."""
    return {"runs": _store().all()[-limit:], "keys_configured": [m["key_env"] for m in route_service.available() if m["runnable"]]}


# ---------------------------------------------------------------- live grid signals (phase 3)
from . import carbon_signals  # noqa: E402


@router.get("/grid/signal")
def grid_signal(zone: str | None = None, watttime_region: str | None = None, controllable: bool = False,
                kind_of_work: str = "api-request"):
    """Average (Electricity Maps) and marginal (WattTime) signals, plus whether shifting can help.

    503 when neither key is configured; values are never invented."""
    avg = marg = None
    errors = []
    if zone:
        try:
            avg = carbon_signals.electricity_maps_latest(zone)
        except carbon_signals.SignalUnavailable as e:
            errors.append(str(e))
    if watttime_region:
        try:
            marg = carbon_signals.watttime_marginal(watttime_region)
        except carbon_signals.SignalUnavailable as e:
            errors.append(str(e))
    if not (avg or marg):
        raise HTTPException(503, "; ".join(errors) or "Give zone and/or watttime_region.")
    return {"average": avg, "marginal": marg, "errors": errors,
            "advice": carbon_signals.advise(controllable=controllable, kind_of_work=kind_of_work, average=avg, marginal=marg)}


# ---------------------------------------------------------------- enterprise usage logs (phase 3)
from . import enterprise  # noqa: E402


class UsageLogIn(BaseModel):
    csv_text: str = Field(..., max_length=20_000_000)
    quality: Literal["draft", "standard", "high", "critical"] = "standard"
    months_in_log: float | None = Field(None, gt=0, le=36)


@router.post("/enterprise/analyze")
def enterprise_analyze(u: UsageLogIn):
    """Department cost/emissions and substitution opportunities from an anonymized usage export.

    Text columns are dropped and users hashed before analysis; the upload is not stored."""
    obs: dict = {}
    for o in _store().outcomes():
        s, n = obs.get((o["model"], o["category"]), (0, 0))
        obs[(o["model"], o["category"])] = (s + int(o["ok"]), n + 1)
    out = enterprise.analyze(u.csv_text, quality=u.quality, observed=obs, months_in_log=u.months_in_log)
    if "error" in out:
        raise HTTPException(422, out["error"])
    return out


# ---------------------------------------------------------------- phase 4: free grid data + DukeGPT module
from . import dukegpt, grid_data  # noqa: E402


@router.get("/grid/public")
def grid_public(source: Literal["neso", "eia930", "egrid_states", "ember", "oge"] = "neso"):
    """Cached free public grid data with its kind (basis/type/scope) and freshness. No keys needed."""
    c = grid_data.load_cache(source)
    if not c:
        raise HTTPException(404, f"No cached {source} data; run scripts/fetch_grid_data.py")
    from .monitor import GRID_MAX_AGE_DAYS
    return {**c, "freshness": grid_data.freshness(c["meta"], GRID_MAX_AGE_DAYS[source])}


class DukeIn(BaseModel):
    csv_text: str = Field(..., max_length=50_000_000)
    alt_model: str | None = None
    alt_region: str | None = None


@router.post("/dukegpt/analyze")
def dukegpt_analyze(d: DukeIn):
    """Institutional usage records -> energy/carbon per token and per completed task, scenarios, and gaps."""
    out = dukegpt.analyze(d.csv_text, alt_model=d.alt_model, alt_region=d.alt_region)
    if "error" in out:
        raise HTTPException(422, out["error"])
    return out


# ---------------------------------------------------------------- DukeGPT integration: Duke AI Gateway
from . import duke_gateway  # noqa: E402


@router.get("/duke/gateway/models")
def duke_gateway_models():
    """Models the Duke AI Gateway offers to the backend's key (free call). Key stays on the server."""
    g = duke_gateway.DukeGateway()
    if not g.configured:
        raise HTTPException(503, f"Duke AI Gateway key not configured on this server ({duke_gateway.KEY_ENV}).")
    return {"models": g.list_models(), "note": "Hosting hints come from gateway configuration and are not verified."}


class DukeCompareIn(BaseModel):
    models: list[str] = Field(..., min_length=1, max_length=100)
    input_tokens: int = Field(800, ge=0, le=2_000_000)
    output_tokens: int = Field(400, ge=1, le=200_000)


@router.post("/duke/gateway/compare")
def duke_gateway_compare(c: DukeCompareIn):
    """Modeled footprint of one request on each named model. Sends nothing to Duke."""
    return {"rows": duke_gateway.DukeGateway(api_key=None).compare(c.models, input_tokens=c.input_tokens, output_tokens=c.output_tokens)}


class DukeReceiptIn(BaseModel):
    model: str
    usage: dict
    api_base: str | None = None


@router.post("/duke/receipt")
def duke_receipt(r: DukeReceiptIn):
    """Environmental receipt from usage a gateway or Open WebUI reported (token counts only, no text)."""
    return duke_gateway.receipt(r.model, r.usage, headers={"x-litellm-model-api-base": r.api_base} if r.api_base else None)


@router.get("/infrastructure/datacenters")
def datacenters(provider: str | None = None):
    """Published data center campuses / cloud regions / geographies with PUE, WUE, grid factor and a map point
    (the named town, never a building)."""
    d = infra.datacenters()
    sites = [s for s in d["sites"] if provider is None or s["provider"] == provider]
    return {"version": d["version"], "rules": d["rules"], "map_source": d["map_source"], "sites": sites}


@router.get("/infrastructure/processing")
def processing():
    """How each AI service or deployment option constrains where inference runs, as location-evidence levels."""
    d = infra.datacenters()
    return {"levels": d["levels"], "modes": d["processing"]}


# ---------------------------------------------------------------- 2.0 phase 3: Clean Energy AI
from . import clean_energy  # noqa: E402


@router.get("/clean/hours")
def clean_hours(ba: str = "DUK"):
    """Average estimated grid intensity by local hour (last 7 days, EIA-930-based). A pattern, not a forecast."""
    out = clean_energy.hourly_pattern(ba)
    if out.get("status") == "unavailable":
        raise HTTPException(404, f"No hourly data for balancing authority {ba}")
    return out


class SimIn(BaseModel):
    wh_per_answer: dict
    answers_per_day: float = Field(..., ge=0, le=1e7)
    people: int = Field(1, ge=1, le=10_000_000)
    days_per_year: int = Field(250, ge=1, le=366)
    years: float = Field(1, gt=0, le=50)
    kg_per_kwh: dict | None = None
    ml_per_answer: dict | None = None


@router.post("/clean/simulate")
def clean_simulate(s: SimIn):
    """Cumulative modeled impact with EPA equivalencies (size comparison only)."""
    return clean_energy.simulate(**s.model_dump())
