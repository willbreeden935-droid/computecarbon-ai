"""Enterprise REST API.  Run:  uvicorn computecarbon.api:app --reload   Docs at /docs"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from . import carbon, monitor
from .api_v1 import router as v1_router
from .estimator import catalog, estimate_call
from .router import recommend, Constraints, compare_strategies
from .savings import annual_savings
from .tracking import Tracker

app = FastAPI(title="ComputeCarbon AI", version="0.1.0",
              description="Estimate, compare and optimize the cost, energy and emissions of completed AI tasks.")
app.include_router(v1_router)
tracker = Tracker("computecarbon.db")


class EstimateIn(BaseModel):
    model_id: str
    input_tokens: int = 0
    output_tokens: int
    grid_zone: str | None = None


class RouteIn(BaseModel):
    task_type: str
    quality: str = "standard"
    priority: str = "balanced"
    max_cost_usd: float | None = None
    max_seconds: float | None = None
    approved_providers: list[str] | None = None
    local_only: bool = False
    input_tokens: int | None = None
    output_tokens: int | None = None


class CallIn(BaseModel):
    task_id: str
    model_id: str | None = None
    kind: str = "llm"
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float | None = None
    is_retry: bool = False
    cached: bool = False
    measured_kwh: float | None = None


@app.get("/models")
def models():
    return catalog()


@app.post("/estimate")
def estimate(body: EstimateIn):
    try:
        return estimate_call(body.model_id, body.input_tokens, body.output_tokens, body.grid_zone).to_dict()
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/route")
def route(body: RouteIn):
    c = Constraints(quality=body.quality, priority=body.priority, max_cost_usd=body.max_cost_usd,
                    max_seconds=body.max_seconds, approved_providers=body.approved_providers,
                    local_only=body.local_only)
    return recommend(body.task_type, c, body.input_tokens, body.output_tokens)


@app.post("/strategies")
def strategies(portfolio: dict[str, int]):
    return compare_strategies(portfolio)


@app.post("/savings")
def savings(portfolio: list[dict], quality: str = "standard", priority: str = "balanced"):
    return annual_savings(portfolio, quality, priority)


@app.get("/regions")
def regions(energy_kwh_per_task: float = 0.001, tasks: int = 100000, urgent: bool = True, residency: str | None = None):
    return carbon.region_options(energy_kwh_per_task, tasks, urgent, residency)


@app.post("/tasks")
def start_task(task_type: str):
    import uuid
    import time
    tid = str(uuid.uuid4())
    tracker.db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?)", (tid, task_type, time.time(), None, None, None, None, "{}"))
    tracker.db.commit()
    return {"task_id": tid}


@app.post("/tasks/call")
def add_call(body: CallIn):
    d = body.model_dump()
    tid = d.pop("task_id")
    return {"call_id": tracker.record_call(tid, **d)}


@app.post("/tasks/{task_id}/finish")
def finish(task_id: str, succeeded: bool, quality: float | None = None):
    import time
    tracker.db.execute("UPDATE tasks SET finished=?, succeeded=?, quality_score=? WHERE task_id=?",
                       (time.time(), int(succeeded), quality, task_id))
    tracker.db.commit()
    return tracker.task_summary(task_id)


@app.get("/tasks/{task_id}")
def task(task_id: str):
    return tracker.task_summary(task_id)


@app.get("/overview")
def overview():
    return tracker.portfolio()


@app.get("/monitor")
def run_monitor():
    return monitor.run_all()


class MeterIn(BaseModel):
    pools: list[dict]          # {provider, amount_usd, start, end}
    usage: list[dict]          # {team, task_type, per_day, model_id}
    carbon_budget_kg: float | None = None
    internal_carbon_price_usd_per_t: float = 0.0


@app.post("/credits/meter")
def credits_meter(body: MeterIn):
    import datetime as dt
    from .credits import Pool, TeamUsage, Policy, meter
    pools = [Pool(p["provider"], p["amount_usd"], dt.date.fromisoformat(p["start"]), dt.date.fromisoformat(p["end"]))
             for p in body.pools]
    usage = [TeamUsage(**u) for u in body.usage]
    return meter(pools, usage, Policy(body.carbon_budget_kg, body.internal_carbon_price_usd_per_t))
