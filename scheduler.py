import argparse
import json
import math


def _elig(job, devs):
    ok, reasons = [], set()
    m, vr = job["model"], job["vram"]
    for name in sorted(devs):
        d = devs[name]
        rates = d.get("rates", {}).get(m)
        if not rates or rates[0] <= 0 or rates[1] <= 0:
            reasons.add("unsupported_model_or_rate")
            continue
        if vr > d["vram"]:
            reasons.add("insufficient_vram")
            continue
        ok.append(name)
    return ok, ("|".join(sorted(reasons)) if not ok else None)


def _est(job, dev, st):
    pf, dc = dev["rates"][job["model"]]
    t0 = max(float(job["arrival"]), st["ready"])
    ld = float(dev["load"]) if st["cur"] != job["model"] else 0.0
    dur = float(job["prompt"]) / pf + float(job["out"]) / dc
    return t0, t0 + ld + dur


def validate_inputs(jobs, devices):
    def valid(x, positive=False):
        return type(x) in (int,float) and math.isfinite(x) and (x > 0 if positive else x >= 0)
    if not isinstance(jobs,list) or not isinstance(devices,dict): raise ValueError("invalid input types")
    seen=set()
    for j in jobs:
        if not isinstance(j,dict) or not isinstance(j.get("id"),str) or not j["id"] or j["id"] in seen: raise ValueError("unique string job id required")
        seen.add(j["id"])
        if not isinstance(j.get("model"),str) or not j["model"] or not all(valid(j.get(k)) for k in ("arrival","prompt","out","vram")) or not valid(j["prompt"]+j["out"],True): raise ValueError("invalid job values")
    for n,d in devices.items():
        if not isinstance(n,str) or not isinstance(d,dict) or not valid(d.get("vram"),True) or not valid(d.get("load")) or not isinstance(d.get("rates"),dict): raise ValueError("invalid device")
        for m,rate in d["rates"].items():
            if not isinstance(m,str) or not isinstance(rate,(list,tuple)) or len(rate)!=2 or not all(valid(x,True) for x in rate): raise ValueError("invalid model rates")


def schedule(jobs, devices, policy="mef"):
    validate_inputs(jobs, devices)
    if policy not in ("rr", "mef"):
        raise ValueError(f"unknown policy: {policy}")
    names = sorted(devices)
    state = {n: {"ready": 0.0, "cur": None} for n in names}
    ordered = sorted(
        (dict(j) for j in jobs),
        key=lambda x: (float(x["arrival"]), str(x["id"])),
    )
    rr_idx = 0
    rows = []
    for job in ordered:
        ok, err = _elig(job, devices)
        if not ok:
            rows.append({
                "id": job["id"],
                "device": None,
                "start": None,
                "end": None,
                "rejected": err or "ineligible",
            })
            continue
        if policy == "rr":
            chosen = None
            for off in range(len(names)):
                cand = names[(rr_idx + off) % len(names)]
                if cand in ok:
                    chosen = cand
                    rr_idx = (rr_idx + off + 1) % len(names)
                    break
            st_t, end_t = _est(job, devices[chosen], state[chosen])
        else:
            best = min(
                ok,
                key=lambda n: (_est(job, devices[n], state[n])[1], n),
            )
            chosen = best
            st_t, end_t = _est(job, devices[chosen], state[chosen])
        state[chosen]["ready"] = end_t
        state[chosen]["cur"] = job["model"]
        rows.append({
            "id": job["id"],
            "device": chosen,
            "start": round(st_t, 6),
            "end": round(end_t, 6),
            "rejected": None,
        })
    return rows


def _p95(vals):
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = max(0, math.ceil(0.95 * len(s)) - 1)
    return s[idx]


def metrics(rows, jobs):
    amap = {j["id"]: float(j["arrival"]) for j in jobs}
    done = [r for r in rows if r.get("rejected") is None]
    rej = len(rows) - len(done)
    if not done:
        return {
            "makespan": 0.0,
            "mean_wait": 0.0,
            "p95_latency": 0.0,
            "completed": 0,
            "rejected": rej,
            "throughput": 0.0,
        }
    waits = [r["start"] - amap[r["id"]] for r in done]
    lats = [r["end"] - amap[r["id"]] for r in done]
    t_min = min(amap[r["id"]] for r in done)
    t_max = max(r["end"] for r in done)
    span = max(0.0, t_max - t_min)
    return {
        "makespan": round(span, 6),
        "mean_wait": round(sum(waits) / len(waits), 6),
        "p95_latency": round(_p95(lats), 6),
        "completed": len(done),
        "rejected": rej,
        "throughput": round(len(done) / span, 6) if span > 0 else 0.0,
    }


DEMO_DEVICES = {
    "gpu0": {"vram": 24, "load": 2.0, "rates": {"7b": (2000, 100), "13b": (1000, 50)}},
    "gpu1": {"vram": 16, "load": 1.5, "rates": {"7b": (1500, 80)}},
}

DEMO_JOBS = [
    {"id": "j1", "arrival": 0.0, "model": "7b", "prompt": 1000, "out": 200, "vram": 14},
    {"id": "j2", "arrival": 0.2, "model": "7b", "prompt": 1500, "out": 160, "vram": 14},
    {"id": "j3", "arrival": 0.5, "model": "13b", "prompt": 1000, "out": 100, "vram": 22},
    {"id": "j4", "arrival": 1.0, "model": "7b", "prompt": 600, "out": 80, "vram": 12},
    {"id": "j5", "arrival": 1.2, "model": "70b", "prompt": 500, "out": 50, "vram": 40},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", help="Optional JSON file with jobs and devices")
    args = ap.parse_args()
    if args.input:
        with open(args.input, "r", encoding="utf-8") as f:
            data = json.load(f)
        jobs, devs = data["jobs"], data["devices"]
    else:
        jobs, devs = DEMO_JOBS, DEMO_DEVICES
    out = {}
    for pol in ("rr", "mef"):
        r = schedule(jobs, devs, pol)
        out[pol] = {"rows": r, "metrics": metrics(r, jobs)}
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
