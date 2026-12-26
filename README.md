![Dual-GPU LLM Scheduler](docs/cover.svg)

# Dual-GPU LLM Scheduling Lab

Local-first scheduling experiment comparing round robin (RR) and minimum estimated finish time (MEF) on heterogeneous GPUs. The deterministic planner checks model support and VRAM, predicts completion from calibrated prefill/decode rates, and serializes requests per device while allowing concurrent execution across devices.

## Quick start

Python 3.10+, standard library only. No GPU, API key, network or model download is needed for the default tests.

    python scheduler.py
    python validate.py
    python scheduler.py --input benchmark_input.json
    python validate_workload.py
    python test_live.py
    python test_busy_retry.py
    python run_varied_live.py --policy mef

The last command is dry run. Tests cover 100 synthetic seeds with 60 requests each under both policies, eligibility, serial resource order, deterministic scheduling, event times and invalid inputs. The workload validator independently recomputes 600 generated answers: these are not measures of actual LLM accuracy. Mock callbacks verify cross-device concurrency. Busy retry tests check bounded retry of explicit pre-execution lock refusal, not other HTTP or ambiguous errors.

## Architecture

- scheduler.py: deterministic planner, metrics, configurable model rates, VRAM and load estimates.
- workload.py: synthetic mixed-length questions and exact typed JSON validation.
- live_dispatch.py: serial queues per eligible device, concurrent device workers, injectable inference callback.
- run_varied_live.py: optional example adapter for an owner-controlled compatible hub (authenticated GET /api/state and POST /api/action). Hub and models are NOT bundled. Manually load the same Gemma12B profile on both GPUs, ensure fresh idle telemetry, and explicitly run python run_varied_live.py --live --hub-url http://127.0.0.1:3010 --policy mef (or use your own compatible origin). It cannot start or stop models, does not perform inference in dry-run, uses the hub-provided CSRF token, and rejects redirects. The operator must provision and authorize the hub.
- results/: measured aggregate observations only; no private environment identifiers, user data or raw model responses.

MEF estimates finish as max(arrival, device-ready) + model-switch load + input-tokens/prefill-rate + output-tokens/decode-rate. This is a greedy heuristic, not an optimal global scheduler.

## Evidence

RTX 5080 (16 GB) and RTX 3080 (10 GB), resident Gemma12B profiles. Wall times exclude cold starts. Input-token estimates are heuristic. Different worker settings, cache/order and API overhead can affect results.

| Warm 6-question batch, two rounds | Mean wall s | Exact correct |
|---|---:|---:|
| 5080 only | 2.117 | 12/12 |
| RR | 1.469 | 12/12 |
| MEF | 1.391 | 12/12 |

| Mixed 12-question batch, two rounds | Mean raw wall s | Completed / 24 | Exact correct / 24 |
|---|---:|---:|---:|
| Single (baseline) | 6.118 | 23 | 12 |
| RR (baseline) | 4.523 | 24 | 12 |
| MEF (baseline) | 3.282 | 23 | 11 |
| Single (busy-retry revision) | 7.531 | 24 | 12 |
| RR (busy-retry revision) | 4.657 | 24 | 12 |
| MEF (busy-retry revision) | 13.774 | 23 | 12 |

Both dual policies overlapped execution, with no same-device overlap. Baseline had two 5080 HTTP 409 responses; bodies were not captured. Source inspection identified a pre-execution lock refusal as one plausible mechanism. The revision retries only that documented error with 100/200/400 ms backoff. Unit-injected recoveries passed. No 409 occurred in 72 subsequent attempts; live recovery was not demonstrated. A 3080 HTTP 503 took about 21 s and was not replayed because execution status was uncertain; controller logs show normal received requests, exact cause unconfirmed at the hub/transport boundary. MEF's second round took 24.328 s. Observed errors are retained. In complete revision round 1 MEF 3.219 s, RR 5.078 s and single 8.875 s, all 6/12 correct. These measurements do not establish general latency or throughput superiority.

Medium exact arithmetic/counting tasks all failed and long tasks yielded only 4/8 correct per policy. Dispatch completion does not guarantee answer correctness. Deterministic calculations should use verifiable code where appropriate; independent quality-labeled tasks and controlled error recovery are future work.

The planner and dispatcher were initially generated with Gemini; local Gemma review and independent host tests were used to verify and revise the implementation. All included benchmark prompts are synthetic. This is an educational prototype, not production software.

The CPU simulation is reproducible from source and included synthetic fixtures. Real measurement requires separately provisioned compatible GPUs, models and hub. Observed results are not predictions for other hardware.

### Failure safety after Gemini review

A generic Gemini composite review highlighted that advancing a device queue after an ambiguous 5xx or transport failure could overlap a still-executing request. The adapter now marks those outcomes ambiguous and the dispatcher quarantines that device for the rest of that batch (pending requests recorded as blocked, other GPU proceeds). Exact lock-refusal retry remains narrow and bounded; never replay an ambiguous outcome. CPU-only tests verify a safe 409 followed by 503 is not retried, timeout ambiguity, per-device quarantine and unaffected other-device execution. Existing mock concurrency tests pass. This additional revision was not live benchmarked; the measured tables are from the prior revision. Future controller contract should expose structured pre-execution rejection codes instead of relying on exact error-message compatibility.


## Publication scope
Personal educational home-lab project, AI-assisted implementation and verification. Results are limited to the stated experiments, not production guarantees. Original implementation and approved synthetic fixtures/aggregate measurements are published; private data and third-party model weights, binaries and media are not. Dependencies and upstream sources retain their own licenses. No open-source license is granted for the original code by this portfolio publication.

CI workflow templates are archived in `docs/`; no GitHub Actions workflow is enabled by this publication. Local verification is documented in VERIFICATION.md.

**Verification:** [local checks and limits](VERIFICATION.md).
