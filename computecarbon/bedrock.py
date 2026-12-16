"""Amazon Bedrock execution with CloudTrail region verification (Milestone 2 groundwork).

Flow:
  1. run(): call Bedrock Converse in the source Region (model ID or inference profile).
     Record request ID, token usage, latency.  Prompt text is not stored.
  2. Status starts as "Processing region pending verification".
  3. verify(): look up the CloudTrail event for that request ID in the source Region
     and read additionalEventData.inferenceRegion, the Region AWS reports as having
     processed a cross-Region request.  In-Region calls without a profile run in the
     source Region; CloudTrail still confirms it.
  4. The receipt is recalculated with the verified Region's PUE, WUE and grid (level L1).

CloudTrail identifies an AWS Region, never a building or facility.
Events usually appear in CloudTrail Event history within minutes (AWS says
typically about 5 minutes; not guaranteed).

Needs AWS credentials with bedrock:InvokeModel (or Converse) and
cloudtrail:LookupEvents.  Without credentials every function raises
NotConfigured, and the website keeps working with estimates only.
Running a Bedrock request is billed by AWS: callers must pass allow_charges=True.
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timedelta, timezone

PENDING = "Processing region pending verification"


class NotConfigured(RuntimeError):
    pass


def _client(service: str, region: str):
    try:
        import boto3
        from botocore.exceptions import NoCredentialsError  # noqa: F401
    except ImportError as e:  # pragma: no cover
        raise NotConfigured("boto3 is not installed") from e
    s = boto3.session.Session()
    if s.get_credentials() is None:
        raise NotConfigured("No AWS credentials found (set AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY or a profile).")
    return s.client(service, region_name=region)


def run(model_or_profile_id: str, prompt: str, source_region: str, *, max_tokens: int = 512,
        allow_charges: bool = False, client=None) -> dict:
    """Execute one Converse request.  Returns a pending inference record (no prompt text)."""
    if not allow_charges:
        raise PermissionError("Bedrock requests are billed by AWS. Pass allow_charges=True after the owner approves.")
    c = client or _client("bedrock-runtime", source_region)
    t0 = time.perf_counter()
    resp = c.converse(modelId=model_or_profile_id, messages=[{"role": "user", "content": [{"text": prompt}]}],
                      inferenceConfig={"maxTokens": max_tokens})
    lat = time.perf_counter() - t0
    u = resp.get("usage", {})
    return {
        "inference_id": str(uuid.uuid4()),
        "request_id": resp.get("ResponseMetadata", {}).get("RequestId"),
        "model": model_or_profile_id, "source_region": source_region,
        "is_profile": model_or_profile_id.split(".", 1)[0] in ("us", "eu", "apac", "au", "jp", "global", "ca", "us-gov"),
        "input_tokens": u.get("inputTokens"), "output_tokens": u.get("outputTokens"),
        "latency_s": round(lat, 3), "server_latency_ms": resp.get("metrics", {}).get("latencyMs"),
        "started_at": datetime.now(timezone.utc).isoformat(), "status": PENDING,
        "inference_region": None, "evidence_level": None,
        "output_text": _text(resp),
    }


def _text(resp: dict) -> str:
    try:
        return "".join(b.get("text", "") for b in resp["output"]["message"]["content"])
    except (KeyError, TypeError):
        return ""


def parse_event(event: dict) -> dict | None:
    """Extract region facts from one CloudTrail event (LookupEvents item or raw record)."""
    raw = event.get("CloudTrailEvent", event)
    rec = json.loads(raw) if isinstance(raw, str) else raw
    if rec.get("eventSource") != "bedrock.amazonaws.com":
        return None
    add = rec.get("additionalEventData") or {}
    return {
        "request_id": rec.get("requestID"), "event_name": rec.get("eventName"),
        "event_time": rec.get("eventTime"), "source_region": rec.get("awsRegion"),
        "inference_region": add.get("inferenceRegion"),
        "model": (rec.get("requestParameters") or {}).get("modelId"),
    }


def verify(record: dict, *, client=None, lookback_minutes: int = 60) -> dict:
    """Look up CloudTrail for this request ID and set the verified inference Region."""
    c = client or _client("cloudtrail", record["source_region"])
    start = datetime.fromisoformat(record["started_at"]) - timedelta(minutes=5)
    end = start + timedelta(minutes=lookback_minutes)
    pages = c.get_paginator("lookup_events").paginate(
        LookupAttributes=[{"AttributeKey": "EventSource", "AttributeValue": "bedrock.amazonaws.com"}],
        StartTime=start, EndTime=end)
    for page in pages:
        for ev in page.get("Events", []):
            p = parse_event(ev)
            if p and p["request_id"] == record["request_id"]:
                region = p["inference_region"] or (p["source_region"] if not record.get("is_profile") else None)
                if region:
                    return {**record, "status": "verified", "inference_region": region, "evidence_level": "L1",
                            "cloudtrail": p,
                            "evidence_text": ("CloudTrail additionalEventData.inferenceRegion" if p["inference_region"]
                                              else "CloudTrail event in the source Region (in-Region call)")}
                return {**record, "status": PENDING, "cloudtrail": p,
                        "evidence_text": "CloudTrail event found but it has no inferenceRegion field yet."}
    return {**record, "status": PENDING, "evidence_text": "CloudTrail event not found yet (events can take several minutes)."}
