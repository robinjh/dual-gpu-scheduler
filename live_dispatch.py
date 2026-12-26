from __future__ import annotations
import argparse, json, time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

ALLOWED_NODES = {"3080", "5080"}
MAX_TASKS = 128
MAX_TOKENS = 256
MAX_PROMPT_CHARS = 8192


def _norm_jobs(jobs: dict[str, dict[str, Any]] | list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if isinstance(jobs, dict):
        return dict(jobs)
    if isinstance(jobs, list):
        out: dict[str, dict[str, Any]] = {}
        for j in jobs:
            jid = j["id"]
            if jid in out:
                raise ValueError(f"duplicate job id: {jid}")
            out[jid] = j
        return out
    raise TypeError("jobs must be dict or list")


def execute(
    plan: list[dict[str, Any]],
    jobs: dict[str, dict[str, Any]] | list[dict[str, Any]],
    infer: Callable[[str, str, int], Any],
) -> dict[str, Any]:
    if not callable(infer):
        raise TypeError("infer must be callable")
    if not isinstance(plan, list) or not (1 <= len(plan) <= MAX_TASKS):
        raise ValueError("plan must be a nonempty bounded list")

    job_map = _norm_jobs(jobs)
    seen: set[str] = set()
    queues: dict[str, list[tuple[int, dict[str, Any], dict[str, Any]]]] = {}
    rows: list[dict[str, Any] | None] = [None] * len(plan)

    for idx, item in enumerate(plan):
        jid = item.get("id")
        if not isinstance(jid, str) or not jid or jid in seen:
            raise ValueError(f"invalid or duplicate plan id: {jid}")
        seen.add(jid)
        if jid not in job_map:
            raise ValueError(f"missing job spec: {jid}")
        job = job_map[jid]
        prompt = job.get("prompt_text")
        mt = job.get("max_tokens")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
            raise ValueError(f"invalid prompt_text for {jid}")
        if isinstance(mt, bool) or not isinstance(mt, int) or not (1 <= mt <= MAX_TOKENS):
            raise ValueError(f"max_tokens out of bounds for {jid}")

        rejected = bool(item.get("rejected", False))
        dev = item.get("device")
        if rejected:
            if dev not in (None, "") and dev not in ALLOWED_NODES:
                raise ValueError(f"disallowed node: {dev}")
            rows[idx] = {
                "id": jid, "device": dev, "rejected": True, "status": "rejected",
                "planned_start": item.get("start"), "planned_end": item.get("end"),
                "start": None, "end": None, "result": None, "error": None,
            }
        else:
            if dev not in ALLOWED_NODES:
                raise ValueError(f"disallowed node: {dev}")
            queues.setdefault(dev, []).append((idx, item, job))

    t0 = time.monotonic()

    def _run_device(dev: str, tasks: list[tuple[int, dict[str, Any], dict[str, Any]]]) -> None:
        uncertain = False
        for idx, item, job in tasks:
            if uncertain:
                rows[idx] = {
                    "id": item["id"], "device": dev, "rejected": False, "status": "blocked",
                    "planned_start": item.get("start"), "planned_end": item.get("end"),
                    "start": None, "end": None, "result": None,
                    "error": "Previous request outcome unknown; device quarantined for this batch",
                }
                continue
            s = time.monotonic() - t0
            res, err, status = None, None, "completed"
            try:
                res = infer(dev, job["prompt_text"], job["max_tokens"])
                if isinstance(res, dict) and "status" in res:
                    status = str(res["status"])
                if isinstance(res, dict) and res.get("error"):
                    err = str(res["error"])
                if isinstance(res, dict) and res.get("ambiguous") is True:
                    uncertain = True
            except Exception as exc:
                # The callback may already have reached its worker before raising.
                # Without a structured pre-execution refusal, pending work is unsafe.
                status, err = "error", f"{type(exc).__name__}: callback outcome unknown"
                res = {"status": "error", "ambiguous": True}
                uncertain = True
            e = time.monotonic() - t0
            rows[idx] = {
                "id": item["id"], "device": dev, "rejected": False, "status": status,
                "planned_start": item.get("start"), "planned_end": item.get("end"),
                "start": round(s, 6), "end": round(e, 6), "result": res, "error": err,
            }

    if queues:
        with ThreadPoolExecutor(max_workers=len(queues)) as pool:
            for fut in [pool.submit(_run_device, d, q) for d, q in queues.items()]:
                fut.result()
        makespan = round(time.monotonic() - t0, 6)
    else:
        makespan = 0.0

    final_rows = [r for r in rows if r is not None]
    completed = sum(
        1 for r in final_rows
        if not r["rejected"] and r["error"] is None and r["status"] == "completed"
    )
    return {"rows": final_rows, "makespan": makespan, "completed": completed}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    if ap.parse_args().dry_run:
        sample_plan = [
            {"id": "j1", "device": "5080", "start": 0.0, "end": 0.02, "rejected": False},
            {"id": "j2", "device": "3080", "start": 0.0, "end": 0.03, "rejected": False},
            {"id": "j3", "device": None, "start": None, "end": None, "rejected": True},
        ]
        sample_jobs = {
            "j1": {"prompt_text": "ping 5080", "max_tokens": 32},
            "j2": {"prompt_text": "ping 3080", "max_tokens": 64},
            "j3": {"prompt_text": "skip", "max_tokens": 16},
        }
        def _synth(dev: str, prompt: str, mt: int) -> dict[str, Any]:
            time.sleep(0.01)
            return {"status": "completed", "text": f"{dev}:{mt}:{len(prompt)}"}
        print(json.dumps(execute(sample_plan, sample_jobs, _synth), indent=2))
