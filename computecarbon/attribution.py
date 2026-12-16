"""Location attribution with an explicit evidence hierarchy.

  L1 verified            region recorded for this request by the provider
                         (Amazon Bedrock + CloudTrail additionalEventData.inferenceRegion)
  L2 region-constrained  the deployment is pinned by configuration or contract to a
                         region or geography (in-region Bedrock, Vertex regional endpoint,
                         Azure regional deployment, Anthropic inference_geo=us, ...)
  L3 documented candidates  the provider documents a set of regions the request may use
  L4 unknown             no disclosure; we show a sensitivity range, not a guess

We never infer a processing location from the user's location, IP address, DNS,
latency or traceroute.  CloudTrail identifies an AWS *region*, never a building,
so no level here claims a specific facility.

For L2-L4 with several candidates, low/high are the min/max across candidates and
"central" is their midpoint.  No probability weights are invented.
"""
from __future__ import annotations

from . import infra
from .calc import Triple

LEVELS = {
    "L1": "Verified region (provider-recorded for this request)",
    "L2": "Region-constrained (pinned by your configuration or the provider's contract)",
    "L3": "Documented candidate regions (one of several; not known which)",
    "L4": "Unknown (provider does not disclose; sensitivity range only)",
}

AWS_US = ["us-east-1", "us-east-2", "us-west-1", "us-west-2"]
AWS_EU = ["eu-central-1", "eu-west-1", "eu-west-2", "eu-west-3", "eu-north-1"]
AWS_APAC = ["ap-northeast-1", "ap-northeast-2", "ap-northeast-3", "ap-south-1", "ap-south-2",
            "ap-southeast-1", "ap-southeast-2", "ap-southeast-4"]

# Each deployment: how the request is served and what the provider documents.
DEPLOYMENTS: dict[str, dict] = {
    "bedrock-in-region": {
        "label": "Amazon Bedrock, in-Region (no inference profile)", "provider": "aws", "level": "L2",
        "region_from": "user", "candidates": None,
        "doc": "https://docs.aws.amazon.com/bedrock/latest/userguide/cross-region-inference.html",
        "note": "Requests run in the Region you call. CloudTrail can confirm it (upgrades to L1).",
        "verifiable": True},
    "bedrock-us-profile": {
        "label": "Amazon Bedrock, US cross-Region inference profile (us.*)", "provider": "aws", "level": "L3",
        "region_from": "candidates", "candidates": AWS_US,
        "doc": "https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-support.html",
        "note": ("Destination Regions depend on the model and source Region; AWS says to check them with "
                 "GetInferenceProfile. Candidate list here is the US commercial Regions in our table (assumed). "
                 "CloudTrail inferenceRegion confirms the actual Region (upgrades to L1)."),
        "verifiable": True},
    "bedrock-eu-profile": {
        "label": "Amazon Bedrock, EU cross-Region inference profile (eu.*)", "provider": "aws", "level": "L3",
        "region_from": "candidates", "candidates": AWS_EU,
        "doc": "https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-support.html",
        "note": "Same as the US profile, for EU Regions. Verify destinations with GetInferenceProfile.",
        "verifiable": True},
    "bedrock-global-profile": {
        "label": "Amazon Bedrock, Global cross-Region inference (global.*)", "provider": "aws", "level": "L3",
        "region_from": "candidates", "candidates": AWS_US + AWS_EU + AWS_APAC + ["ca-central-1", "sa-east-1"],
        "doc": "https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html",
        "note": "AWS: destinations include all commercial Regions. CloudTrail inferenceRegion confirms (L1).",
        "verifiable": True},
    "vertex-regional": {
        "label": "Google Vertex AI, regional endpoint", "provider": "google", "level": "L2",
        "region_from": "user_zone", "candidates": None,
        "doc": "https://cloud.google.com/vertex-ai/generative-ai/docs/learn/locations",
        "note": "You choose the endpoint region; Google's data residency terms cover regional endpoints. Per-request proof is not exposed.",
        "verifiable": False},
    "azure-regional": {
        "label": "Azure AI Foundry, Standard (regional) deployment", "provider": "microsoft", "level": "L2",
        "region_from": "user_zone", "candidates": None,
        "doc": "https://learn.microsoft.com/azure/ai-foundry/foundry-models/concepts/deployment-types",
        "note": "Standard deployments process in the deployment's region; Global and Data Zone types do not.",
        "verifiable": False},
    "anthropic-us": {
        "label": "Claude API with inference_geo = us", "provider": "anthropic", "level": "L2",
        "region_from": "candidates_zones", "candidates": ["US-VA", "US-OH", "US-OR", "US-CA"],
        "doc": "https://platform.claude.com/docs/en/build-with-claude/data-residency",
        "note": "Country is contractual (US). Sites are not disclosed; range spans US grids in our table.",
        "verifiable": False},
    "mistral-eu": {
        "label": "Mistral API, EU regional endpoint", "provider": "mistral", "level": "L2",
        "region_from": "candidates_zones", "candidates": ["FRA", "SWE", "DEU", "IRL", "NLD"],
        "doc": "https://docs.mistral.ai/", "note": "EU/EFTA processing is documented; sites are not.",
        "verifiable": False},
    "deepseek-api": {
        "label": "DeepSeek API (deepseek.com)", "provider": "deepseek", "level": "L2",
        "region_from": "candidates_zones", "candidates": ["CHN"],
        "doc": "https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html",
        "note": "DeepSeek's privacy policy says data is stored and processed in the People's Republic of China. Sites are not disclosed.",
        "verifiable": False},
    "default-global": {
        "label": "Provider default API (OpenAI, Claude global, Gemini API, Mistral global, other)",
        "provider": None, "level": "L4", "region_from": "all", "candidates": None, "doc": None,
        "note": "No processing location disclosed. Range spans every grid in our region table; it is a sensitivity range, not a location.",
        "verifiable": False},
    "self-hosted": {
        "label": "Your own server or cloud VM", "provider": None, "level": "L2", "region_from": "user_zone",
        "candidates": None, "doc": None, "note": "You know where it runs. Measured energy (CodeCarbon/NVML) can replace the model.",
        "verifiable": False},
}

# Which access paths exist for each catalog provider (host is not assumed to be the developer).
PROVIDER_PATHS = {
    "Anthropic": ["default-global", "anthropic-us", "bedrock-in-region", "bedrock-us-profile", "bedrock-eu-profile",
                  "bedrock-global-profile", "vertex-regional"],
    "OpenAI": ["default-global", "azure-regional"],
    "Google": ["default-global", "vertex-regional"],
    "Mistral": ["default-global", "mistral-eu"],
    "DeepSeek": ["deepseek-api"],
    "Self-hosted (open weights)": ["self-hosted"],
}


# Generic PUE when the operator publishes nothing (assumed): Uptime Institute 2024 survey average 1.56
# would overstate hyperscalers, so for unknown hyperscale API hosting we span the published
# hyperscaler range (Google fleet TTM to Microsoft global) and label it assumed.
def _unknown_pue() -> Triple:
    g = infra.efficiency("google")["pue"]["value"]
    m = infra.efficiency("microsoft")["pue"]["value"]
    a = infra.efficiency("aws")["pue"]["value"]
    vals = [v for v in (g, m, a) if v]
    return Triple.of(min(vals), max(vals))


def _zone_triple(zones: list[str]) -> tuple[Triple, list[dict]]:
    fs = [infra.grid_factor(z) for z in zones]
    fs = [f for f in fs if f.get("kg_per_kwh") is not None]
    vals = [f["kg_per_kwh"] for f in fs]
    return Triple.of(min(vals), max(vals)), fs


def attribute(deployment: str, region: str | None = None, zone: str | None = None,
              cloudtrail_region: str | None = None) -> dict:
    """Return evidence level, candidate regions, PUE/grid/WUE inputs for one request."""
    d = DEPLOYMENTS[deployment]
    level = d["level"]
    pending = bool(d.get("verifiable")) and not cloudtrail_region
    if cloudtrail_region:
        if d["provider"] != "aws":
            raise ValueError("Only Amazon Bedrock requests can be verified with CloudTrail.")
        if d["candidates"] and cloudtrail_region not in d["candidates"] and deployment != "bedrock-global-profile":
            raise ValueError(f"CloudTrail region {cloudtrail_region} is outside this profile's candidate list; check the profile.")
        level, region = "L1", cloudtrail_region
    out = {"deployment": deployment, "label": d["label"], "level": level, "level_text": LEVELS[level],
           "doc": d["doc"], "note": d["note"], "verification_pending": pending and level != "L1",
           "never_inferred_from": ["your location", "IP address", "DNS", "latency", "traceroute"]}

    if d["provider"] == "aws" and (region or d["region_from"] == "user"):
        if region not in infra.AWS_REGIONS:
            raise ValueError(f"Unknown or unsupported AWS region: {region}")
        name, geo, gz, _ = infra.AWS_REGIONS[region]
        eff = infra.efficiency("aws", region)
        g = infra.grid_factor(gz)
        out.update(regions=[{"region_code": region, "name": name, "grid_zone": gz}],
                   pue=Triple.of(eff["pue"]["value"]), pue_evidence=eff["pue"], wue=eff["wue"],
                   grid=Triple.of(g["kg_per_kwh"]), grid_evidence=[g], gen_water=g["gen_water_l_per_kwh"])
        if pending:
            out["status_text"] = "Processing region pending verification (CloudTrail)" if level != "L2" else \
                "Region set by your endpoint; CloudTrail confirmation pending"
        return out

    if d["region_from"] == "candidates":  # AWS profiles without verification
        rows = [infra.efficiency("aws", r) | {"r": r} for r in d["candidates"]]
        pues = [x["pue"]["value"] for x in rows]
        grid, gev = _zone_triple([infra.AWS_REGIONS[r][2] for r in d["candidates"]])
        wues = [x["wue"] for x in rows]
        out.update(regions=[{"region_code": r, "name": infra.AWS_REGIONS[r][0], "grid_zone": infra.AWS_REGIONS[r][2]}
                            for r in d["candidates"]],
                   pue=Triple.of(min(pues), max(pues)), pue_evidence={"note": "min-max across candidate Regions (AWS CY2025 or latest)"},
                   wue=_wue_span(wues), grid=grid, grid_evidence=gev,
                   gen_water=_mid([g.get("gen_water_l_per_kwh") for g in gev]),
                   status_text="Processing region pending verification (CloudTrail)")
        return out

    if d["region_from"] == "user_zone":
        if not zone:
            raise ValueError("This deployment needs the grid zone of your region (e.g. US-VA, DEU).")
        g = infra.grid_factor(zone)
        eff = infra.efficiency(d["provider"]) if d["provider"] else None
        pue = Triple.of(eff["pue"]["value"]) if eff and eff["pue"].get("value") else _unknown_pue()
        out.update(regions=[{"grid_zone": zone}], pue=pue,
                   pue_evidence=eff["pue"] if eff else {"note": "Operator PUE unknown; hyperscaler published range (assumed)"},
                   wue=eff["wue"] if eff else None, grid=Triple.of(g["kg_per_kwh"]), grid_evidence=[g],
                   gen_water=g.get("gen_water_l_per_kwh"))
        return out

    zones = d["candidates"] if d["region_from"] == "candidates_zones" else sorted({v[2] for v in infra.AWS_REGIONS.values()} | {"WOR"})
    grid, gev = _zone_triple(zones)
    if d["region_from"] == "all":
        w = infra.grid_factor("WOR")["kg_per_kwh"]
        grid = Triple(grid.low, w, grid.high)  # central = world average for unknown location (assumed)
    out.update(regions=[{"grid_zone": z} for z in zones], pue=_unknown_pue(),
               pue_evidence={"note": "Host does not publish PUE for this service; range spans AWS, Google and Microsoft published fleet values (assumed)"},
               wue=None, grid=grid, grid_evidence=gev, gen_water=_mid([g.get("gen_water_l_per_kwh") for g in gev]))
    return out


def _mid(vals):
    v = [x for x in vals if x is not None]
    return (min(v) + max(v)) / 2 if v else None


def _wue_span(wues: list[dict]) -> dict:
    rep = [w for w in wues if w.get("status") == "reported"]
    if not rep:
        return {"status": "unknown"}
    lo = min(rep, key=lambda w: w["value"])
    hi = max(rep, key=lambda w: w["value"])
    return {**hi, "value": hi["value"], "range": [lo["value"], hi["value"]],
            "note": "Highest published WUE among candidate Regions (conservative); some candidates report N/A."}
