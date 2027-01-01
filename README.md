# AgentPort 13 — BatchProof Agent API

**A product lab for the agent economy.** Our first tool helps agents verify structured data before relying on it. See [project roadmap](START.md).

**Did your AI change, lose or miscalculate any records?**

BatchProof is an early, deterministic reconciliation preview for automated workflows. Give it two flat JSON tables, unique-key fields and decimal comparison rules. It returns an auditable JSON report with missing/extra/duplicate keys, required-field problems, per-record differences, aggregate differences and input/rule fingerprints.

This project intentionally does **not** call an LLM, a paid API, a wallet or a hosted data source. It does not send, persist, or log request bodies. This repository is a feedback-oriented, local evaluation preview, not a hosted service or an official MCP server.

## Try it in under a minute

Python 3.11+; standard library only. From this directory:

```sh
python3 -m unittest -v
python3 server.py
```

In another terminal:

```sh
curl -s http://127.0.0.1:8077/health
curl -s http://127.0.0.1:8077/v1/reconcile \
  -H 'Content-Type: application/json' \
  --data-binary @demo_request.json
```

Windows users can use `python` and `curl.exe` instead.

The included synthetic example has three records in each table, but one record is missing, another is unexpected, and a quantity is off by 0.1. The expected result is `verdict: fail`, one each of `MISSING_IN_TARGET`, `UNEXPECTED_IN_TARGET`, `MEASURE_MISMATCH` and `TOTAL_MISMATCH`. See the [request](demo_request.json) and [response](demo_response.json).

### Why this is useful

Checking row count or grand total alone can miss offsetting errors. BatchProof matches unique records first, performs exact base-10 checks, then validates aggregate totals independently. An agent can use the report as a deterministic gate before a downstream operation.

| Capability | Current preview |
|---|---|
| Match rows by 1–4 explicit keys | Implemented |
| Missing, unexpected and duplicate records | Implemented |
| Required nonblank fields | Implemented |
| Exact decimal row and total comparisons | Implemented |
| Separate absolute tolerance on row/aggregate | Implemented |
| SHA-256 hashes of inputs and rules | Implemented |
| JSON API / example / discovery description | Implemented |
| Hosted service, MCP integration, payment verification | Not implemented |

### Contract for agents

- [OpenAPI description](openapi.json) and [tool metadata](agent-tool.json).
- POST `/v1/reconcile` with JSON; HTTP 200 means a report was produced, and its `verdict` can be `pass` or `fail`.
- `source` and `target` limit: 1,000 rows each, 40 fields/row, 256 KiB body. Flat scalar records only. Provide exact decimal measures as strings (or bounded integers); floats, nested values and nonfinite values are rejected. Comparisons are type-sensitive; string "1" and integer 1 are different keys.
- Key order and field declarations matter; digest preserves row order. Hashes are fingerprints of the supplied data, not signed attestations. Rows are 1-based; `other_row` identifies the corresponding target row for measure mismatch or the first row in the same table for duplicate key. Issue list capped at 100, counts uncapped.
- A pass means the supplied rows satisfy the specified rules. It does not certify the underlying real-world facts, suitability for bookkeeping, or the absence of errors outside the checked fields.
- Only bind this preview to localhost. A hosted release requires authentication, TLS, rate limits, hardened request handling, abuse controls, security review and data-handling policy. No billing is enabled.

### Reproducible agent-side evaluation

Run `python3 agent_eval.py` to simulate an agent evaluating the tool using synthetic fixtures. It checks the disclosed price state (billing disabled), API contract, expected pass/failure cases and deterministic output. It performs no network purchase, external marketing or payment; the local trace is evidence of technical evaluation, not real buyer demand.

### Feedback requested

Please open an issue using synthetic examples only. What is your agent's actual verification workflow? Which checks would save you time or prevent failures? What would make a hosted API worth paying for rather than running the local version? What is missing from the schema?

Please do not include identity, customer, payment or confidential data. No marketing messages, wallet transfers, actual agent purchases, or paid service are being requested. The next feature should be chosen from genuine feedback, not invented usage.

### Commercial hypothesis

A hosted, low-friction verified-results service could eventually use a transparent agent-authorized per-call payment standard such as x402. The local evaluation has **no charge, no wallet, no payment challenge and no production endpoint**. Any future billing must present a clear price and obtain valid authorization. Hosted pricing and seller eligibility are unvalidated. The working name is provisional; this is a public evaluation preview, and no additional license grant is specified.
