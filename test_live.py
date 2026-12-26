from live_dispatch import execute
import threading,time,json
from pathlib import Path
P=Path(__file__).resolve().parent
plan=[{'id':'a','device':'3080'},{'id':'b','device':'5080'},{'id':'c','device':'3080'},{'id':'d','device':'5080'},{'id':'x','device':None,'rejected':'insufficient_vram'}]
jobs={x['id']:{'prompt_text':x['id'],'max_tokens':64} for x in plan}
barrier=threading.Barrier(2); seen=[];lock=threading.Lock();active=set()
def mock(node,prompt,tokens):
    with lock:
        assert node not in active;active.add(node);seen.append(prompt)
    try:
        if prompt in ('a','b'):barrier.wait(timeout=2)
        time.sleep(.025)
        if prompt=='d':raise RuntimeError('injected failure')
        return {'status':'completed','text':'ok'}
    finally:
        with lock:active.remove(node)
r=execute(plan,jobs,mock);d={x['id']:x for x in r['rows']};assert set(seen)=={'a','b','c','d'} and len(seen)==4
assert d['a']['start']<d['b']['end'] and d['b']['start']<d['a']['end']
assert d['a']['end']<=d['c']['start'] and d['b']['end']<=d['d']['start'] and r['completed']==3 and d['x']['status']=='rejected' and d['d']['status']=='error'
for bad in [[{'id':'a','device':'external'}],[{'id':'a','device':'3080'},{'id':'a','device':'5080'}]]:
    try:execute(bad,jobs,mock);raise AssertionError('bad plan accepted')
    except ValueError:pass
(P/'live_adapter_mock_validation.json').write_text(json.dumps(r,indent=2),encoding='utf-8')
print('PASS simultaneous mock worker calls, serial per GPU, rejection, failure/no retry, preflight invalid nodes/duplicate IDs')
