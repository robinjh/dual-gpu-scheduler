"""Synthetic benchmark workload generator.

`prompt` and `out` are heuristic char-based token estimates, distinct
from measured model tokenizer counts.
"""

import json
import random
import re

MODEL = "Gemma12B"
VRAM = 8900
MAX_TOKENS = 128
RULE = 'Return ONLY exact JSON {"answer": <value>} with no extra text.'


def est_tokens(text):
    """Heuristic token estimate (~4 ASCII chars/token), not measured."""
    return max(1, (len(text) + 3) // 4)


def _code(rng):
    return rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") + rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ")


def _short(rng, k):
    if k % 2 == 0:
        a, b, c = rng.randint(10, 99), rng.randint(10, 99), rng.randint(1, 50)
        return f"Compute ({a} + {b} - {c}). {RULE}", a + b - c
    nums = rng.sample(range(1, 100), 7)
    return f"Sort ascending as JSON int list: {nums}. {RULE}", sorted(nums)


def _medium(rng, k):
    if k % 2 == 0:
        pool = [_code(rng) for _ in range(36)]
        items = [rng.choice(pool) for _ in range(150)]
        p = f"Count unique 2-letter codes.\nItems: {', '.join(items)}\n{RULE}"
        return p, len(set(items))
    nums = [rng.randint(1, 15) for _ in range(160)]
    p = f"Sum these integers.\nNumbers: {', '.join(map(str, nums))}\n{RULE}"
    return p, sum(nums)


def _long(rng, k):
    rows = rng.randint(190, 250)
    tags = [_code(rng) for _ in range(12)]
    recs = [(f"R{i:03d}", rng.choice(tags), rng.randint(10, 99)) for i in range(rows)]
    tbl = "\n".join(["id,tag,val"] + [f"{r[0]},{r[1]},{r[2]}" for r in recs])
    if k % 2 == 0:
        rid, _, val = rng.choice(recs)
        q, ans = f"What is integer val for id {rid}?", val
    else:
        tag = rng.choice(tags)
        q = f"How many rows have tag {tag}?"
        ans = sum(1 for _, t, _ in recs if t == tag)
    return f"{q}\n{tbl}\n{RULE}", ans


def make_jobs(seed=42, n=12):
    rng = random.Random(seed)
    fns = (_short, _medium, _long)
    jobs = []
    for i in range(n):
        prompt_text, ans = fns[i % 3](rng, i // 3)
        if len(prompt_text) >= 4000:
            raise ValueError("prompt_text must be < 4000 chars")
        expected = {"answer": ans}
        out_est = max(8, est_tokens(json.dumps(expected, separators=(",", ":"))) + 4)
        jobs.append({
            "id": f"job_{i:02d}",
            "arrival": 0,
            "model": MODEL,
            "prompt": est_tokens(prompt_text),
            "out": out_est,
            "vram": VRAM,
            "prompt_text": prompt_text,
            "max_tokens": MAX_TOKENS,
            "expected": expected,
        })
    return jobs


def _exact_eq(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_exact_eq(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_exact_eq(x, y) for x, y in zip(a, b))
    return a == b


def validate_answer(content, expected):
    if not isinstance(content, str):
        return False
    s = content.strip()
    m = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", s, re.S | re.I)
    raw = m.group(1).strip() if m else s
    try:
        parsed = json.loads(raw)
    except ValueError:
        return False
    if not isinstance(parsed, dict) or set(parsed.keys()) != {"answer"}:
        return False
    return _exact_eq(parsed, expected)


if __name__ == "__main__":
    print(json.dumps({"token_basis": "estimated_not_measured", "jobs": make_jobs()}, indent=2))
