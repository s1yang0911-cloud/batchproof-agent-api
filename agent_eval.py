"""Local buyer-side evaluation. Synthetic records only; no purchases or traffic."""
import json
from pathlib import Path
from time import perf_counter_ns
from batchproof import reconcile

ROOT = Path(__file__).resolve().parent

def evaluate():
    contract = json.loads((ROOT / "agent-tool.json").read_text())
    api = json.loads((ROOT / "openapi.json").read_text())
    sample = json.loads((ROOT / "demo_request.json").read_text())
    expected = json.loads((ROOT / "demo_response.json").read_text())
    sample_start = perf_counter_ns()
    result = reconcile(sample)
    elapsed = perf_counter_ns() - sample_start
    clean = {"source": [{"id": "S1", "amount": "0.10"}],
             "target": [{"id": "S1", "amount": "0.10"}],
             "keys": ["id"], "measures": [{"field": "amount"}]}
    checks = {
        "billing_disabled": contract["payment"]["enabled"] is False,
        "local_endpoint": contract["endpoint"].startswith("http://127.0.0.1:"),
        "api_contract": "/v1/reconcile" in api["paths"],
        "clean_passes": reconcile(clean)["verdict"] == "pass",
        "sample_matches_expected": result == expected,
        "deterministic": result == reconcile(sample),
    }
    return {
        "version": contract["version"], "mode": "synthetic_local_evaluation",
        "external_api_calls": 0, "payments_attempted": 0,
        "external_provider_charge": "0", "checks": checks,
        "issue_counts": result["issue_counts"],
        "sample_local_compute_ms": round(elapsed / 1e6, 3),
        "decision": "eligible_for_local_evaluation" if all(checks.values()) else "reject_preview",
        "limitations": "One synthetic evaluation; no actual buyer, runtime cost estimate, sale or demand measurement."
    }

if __name__ == "__main__":
    result = evaluate()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if all(result["checks"].values()) else 1)
