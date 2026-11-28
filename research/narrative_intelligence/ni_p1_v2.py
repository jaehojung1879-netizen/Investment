"""NI-P1 v2 request builder and offline validator. Builds bytes; never calls a model.

This module has no network client and imports no provider SDK. It reproduces the
NI-P1 v1 (rejected GPT-4.1) wire hashes from the preserved frozen inputs to prove
the model-independent bytes are unchanged, then builds the v2 OpenAI Responses
request bodies that replace only the GPT-4.1 model and parameter fields.

Status: HOLD. Building these bytes is not authorization to send them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent / "ni_p1"
PRESERVED = HERE / "preserved"
FROZEN_INPUTS = PRESERVED / "ni-p1-frozen-inputs.json"
FROZEN_INPUTS_SHA256 = "83dfdb5ee609fa3d833131cd1fc50346ac286786c378d82ebd0882d50f23e762"

# v1 wire hashes from preserved/ni-p1-v1-REJECTED.json (comment 7229934467).
V1_HASHES = {
    "system_prompt": "462b2f696a33eda427fe531b106d95bdca11ea41df6b811b837cde4737d51e0e",
    "user_template": "7b4992f0d74f2f25f0d3c46577e51469da937fcd95b74b54434bc28bf6448683",
    "common_payload": "0cea32f5caf9f8a350d1d4946912604cedc020e977114c714d3097c4e708b0f3",
    "request_A": "9a6a689df38dfec3f2a91f444f92fff2c81221b010f56258890119b1de5632bc",
    "request_B": "cd1dab67f885772de94db5d9a2cb668cb1619d1fe7bd42c7d4923f23d7edd472",
}
V1_TEMPLATE_PLACEHOLDER = " 입력: [PAYLOAD]"

# v2 replaces only these provider fields (owner direction 7231746793).
V2_ENDPOINT = "https://api.openai.com/v1/responses"
V2_MODEL_ID = "gpt-6.2-astra"
V2_REASONING_EFFORT = "max"
V2_MAX_OUTPUT_TOKENS = 128000
SCHEMA_NAME = "ni_p1_forecast"
ABSTAIN = "INSUFFICIENT_EVIDENCE"
OUTPUT_KEYS = ("gdp_saar_pct", "p_negative_headline", "abstention_reason")

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "gdp_saar_pct": {"type": ["number", "null"]},
        "p_negative_headline": {"type": ["number", "null"]},
        "abstention_reason": {"type": ["string", "null"]},
    },
    "required": list(OUTPUT_KEYS),
    "additionalProperties": False,
}

SMOKE_INSTRUCTIONS = (
    "Parameter compatibility check, not a forecast. Return the JSON object "
    "supplied by the user exactly, with the same keys and values."
)
SMOKE_INPUT = '{"gdp_saar_pct":null,"p_negative_headline":null,"abstention_reason":"INSUFFICIENT_EVIDENCE"}'


def cj(obj) -> str:
    """Canonical JSON used for every hashed byte string (v1 rule, reproduced)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha(text: str | bytes) -> str:
    data = text.encode("utf-8") if isinstance(text, str) else text
    return hashlib.sha256(data).hexdigest()


def load_frozen(path: Path = FROZEN_INPUTS) -> dict:
    raw = path.read_bytes()
    if sha(raw) != FROZEN_INPUTS_SHA256:
        raise ValueError("FROZEN_INPUTS_CHANGED")
    return json.loads(raw)


def payload(frozen: dict, arm: str) -> dict:
    if arm == "A":
        cards = frozen["design_slot_without_qualitative_evidence"]
    elif arm == "B":
        cards = frozen["design_slot_with_qualitative_evidence"]
    else:
        raise ValueError("ARM_MUST_BE_A_OR_B")
    return {"common": frozen["common"], "qualitative_evidence": cards}


def user_content(frozen: dict, arm: str) -> str:
    return frozen["user_instruction"] + frozen["user_evidence_separator"] + cj(payload(frozen, arm))


def v1_request(frozen: dict, arm: str) -> dict:
    """The rejected GPT-4.1 body, rebuilt only to prove byte continuity."""
    return {
        "model": "gpt-4.1-2025-04-14",
        "messages": [
            {"role": "system", "content": frozen["system_instruction"]},
            {"role": "user", "content": user_content(frozen, arm)},
        ],
        "temperature": 0, "top_p": 1, "n": 1, "max_completion_tokens": 2048,
        "response_format": {"type": "json_object"}, "service_tier": "default",
        "store": False, "stream": False,
    }


def v1_hashes(frozen: dict) -> dict:
    return {
        "system_prompt": sha(frozen["system_instruction"]),
        "user_template": sha(frozen["user_instruction"] + V1_TEMPLATE_PLACEHOLDER),
        "common_payload": sha(cj(frozen["common"])),
        "request_A": sha(cj(v1_request(frozen, "A"))),
        "request_B": sha(cj(v1_request(frozen, "B"))),
    }


def _responses_body(instructions: str, content: str) -> dict:
    return {
        "model": V2_MODEL_ID,
        "instructions": instructions,
        "input": [{"role": "user", "content": content}],
        "reasoning": {"effort": V2_REASONING_EFFORT},
        "text": {"format": {"type": "json_schema", "name": SCHEMA_NAME,
                            "strict": True, "schema": OUTPUT_SCHEMA}},
        "max_output_tokens": V2_MAX_OUTPUT_TOKENS,
        "store": False,
        "stream": True,
    }


def v2_request(frozen: dict, arm: str) -> dict:
    return _responses_body(frozen["system_instruction"], user_content(frozen, arm))


def smoke_request() -> dict:
    """Same provider parameters, synthetic non-economic content (gate P3)."""
    return _responses_body(SMOKE_INSTRUCTIONS, SMOKE_INPUT)


def v2_hashes(frozen: dict) -> dict:
    a, b = v2_request(frozen, "A"), v2_request(frozen, "B")
    return {
        "output_schema": sha(cj(OUTPUT_SCHEMA)),
        "user_content_A": sha(user_content(frozen, "A")),
        "user_content_B": sha(user_content(frozen, "B")),
        "request_A": sha(cj(a)),
        "request_B": sha(cj(b)),
        "smoke_request": sha(cj(smoke_request())),
    }


def arm_difference(frozen: dict) -> list[str]:
    """Paths where A and B bodies differ; must be only the qualitative slot."""
    a = json.loads(user_content(frozen, "A").split(frozen["user_evidence_separator"], 1)[1])
    b = json.loads(user_content(frozen, "B").split(frozen["user_evidence_separator"], 1)[1])
    diff = [k for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
    ra, rb = dict(v2_request(frozen, "A")), dict(v2_request(frozen, "B"))
    ra.pop("input"), rb.pop("input")
    if ra != rb:
        diff.append("PROVIDER_PARAMETERS")
    return diff


def first_order(tsr_sha256_hex: str) -> str:
    """Pre-committed call order from the T0 token digest: even nibble -> A first."""
    nibble = int(tsr_sha256_hex.strip().lower()[0], 16)
    return "A" if nibble % 2 == 0 else "B"


def validate_output(text: str) -> dict:
    """Offline output rule from the approved design. Never repairs or retries."""
    try:
        obj = json.loads(text)
    except (TypeError, ValueError):
        return {"status": "INVALID", "reason": "NOT_JSON"}
    if not isinstance(obj, dict) or tuple(sorted(obj)) != tuple(sorted(OUTPUT_KEYS)):
        return {"status": "INVALID", "reason": "KEYS"}
    g, p, r = (obj[k] for k in OUTPUT_KEYS)
    for v in (g, p):
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)):
            return {"status": "INVALID", "reason": "NON_FINITE_OR_TYPE"}
    if p is not None and not 0 <= p <= 1:
        return {"status": "INVALID", "reason": "PROBABILITY_RANGE"}
    both = g is not None and p is not None
    if both and r is not None:
        return {"status": "INVALID", "reason": "REASON_WITH_BOTH_VALUES"}
    if not both and r != ABSTAIN:
        return {"status": "INVALID", "reason": "ABSTENTION_REASON"}
    status = "VALID" if both else "ABSTAIN"
    return {"status": status, "gdp_saar_pct": g, "p_negative_headline": p, "abstention_reason": r}


def headline_negative(displayed: str) -> bool:
    """Event = displayed BEA headline strictly below decimal zero; -0.0 is not negative."""
    try:
        value = Decimal(displayed.strip())
    except (InvalidOperation, AttributeError) as exc:
        raise ValueError("HEADLINE_NOT_DECIMAL") from exc
    return value < 0


def losses(point, prob, displayed: str | None) -> dict:
    """Primary absolute error and secondary Brier; missing stays unresolved."""
    if displayed is None:
        return {"abs_error": None, "brier": None, "status": "UNRESOLVED_NO_IMPUTATION"}
    y = Decimal(displayed.strip())
    event = 1 if headline_negative(displayed) else 0
    abs_error = None if point is None else abs(Decimal(str(point)) - y)
    brier = None if prob is None else (Decimal(str(prob)) - event) ** 2
    return {"abs_error": abs_error, "brier": brier, "status": "RESOLVED"}


def upper_bound_cost_usd(frozen: dict, input_usd_per_m=8.0, output_usd_per_m=40.0) -> dict:
    """Upper bound: a token is at least one UTF-8 byte, output capped by max_output_tokens."""
    out = {}
    for name, body in (("A", v2_request(frozen, "A")), ("B", v2_request(frozen, "B")), ("smoke", smoke_request())):
        in_bytes = len((body["instructions"] + body["input"][0]["content"] + cj(OUTPUT_SCHEMA)).encode("utf-8"))
        out[name] = {
            "input_bytes_upper_bound_tokens": in_bytes,
            "max_usd": round(in_bytes * input_usd_per_m / 1e6 + V2_MAX_OUTPUT_TOKENS * output_usd_per_m / 1e6, 4),
        }
    out["total_max_usd"] = round(sum(v["max_usd"] for v in out.values() if isinstance(v, dict)), 4)
    return out


def write_requests(outdir: Path, frozen: dict) -> dict:
    """Writes exact request bytes for the administrator. Sends nothing."""
    outdir.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, body in (("request_A.json", v2_request(frozen, "A")),
                       ("request_B.json", v2_request(frozen, "B")),
                       ("smoke_request.json", smoke_request())):
        data = cj(body).encode("utf-8")
        (outdir / name).write_bytes(data)
        manifest[name] = {"bytes": len(data), "sha256": sha(data)}
    (outdir / "MANIFEST.json").write_text(cj(manifest) + "\n", encoding="utf-8")
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write-requests", type=Path, default=None)
    args = parser.parse_args(argv)
    frozen = load_frozen()
    if v1_hashes(frozen) != V1_HASHES:
        raise SystemExit("V1_BYTES_NOT_REPRODUCED")
    report = {"v1_reproduced": True, "v2": v2_hashes(frozen),
              "arm_difference": arm_difference(frozen), "cost": upper_bound_cost_usd(frozen)}
    if args.write_requests:
        report["written"] = write_requests(args.write_requests, frozen)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
