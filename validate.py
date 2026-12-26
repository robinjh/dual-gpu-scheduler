import copy,json,math,random,statistics
from pathlib import Path
from scheduler import schedule,metrics
P=Path(__file__).resolve().parent
# Dec 22 actual measured profiles; different batch settings, not a controlled hardware comparison.
# 3080 load observed; 5080 load is an explicitly assumed sensitivity parameter.
DEVICES={"3080":{"vram":10240,"load":2.153,"rates":{"DeepSeek8B":[4041.63,106.57]}},"5080":{"vram":16303,"load":2.5,"rates":{"DeepSeek8B":[4501.62,128.73],"DeepSeek14B":[2937.12,75.03]}}}
def jobs(seed,n=60):
    r=random.Random(seed);a=0;out=[]
    for i in range(n):
        a+=r.choice([0,.1,.4,1.5]);m=r.choices(['DeepSeek8B','DeepSeek14B','unsupported'],[.72,.25,.03])[0]
        out.append(dict(id=f'j{i:03}',arrival=round(a,2),model=m,prompt=r.randint(128,1500),out=r.randint(64,800),vram={'DeepSeek8B':7054,'DeepSeek14B':10956,'unsupported':25000}[m]))
    return out

def verify(j,dev,pol):
    before=copy.deepcopy((j,dev)); rows=schedule(j,dev,pol);assert (j,dev)==before and rows==schedule(j,dev,pol)
    by={x['id']:x for x in j}; assert len(rows)==len(j)==len({x['id'] for x in rows});last={n:(0,None) for n in dev}
    for x in rows:
        q=by[x['id']];eligible=[n for n,d in dev.items() if q['model'] in d['rates'] and q['vram']<=d['vram']]
        if not eligible:assert x['rejected'] and x['device'] is None;continue
        assert not x['rejected'] and x['device'] in eligible;n=x['device'];d=dev[n];prev,m=last[n];pf,dc=d['rates'][q['model']]
        expstart=max(q['arrival'],prev);expend=expstart+(d['load'] if m!=q['model'] else 0)+q['prompt']/pf+q['out']/dc
        assert abs(x['start']-expstart)<.00001 and abs(x['end']-expend)<.00002
        last[n]=(expend,q['model'])
    return metrics(rows,j)

if __name__=='__main__':
    vals=[]
    for seed in range(100):
        j=jobs(seed); a=verify(j,DEVICES,'rr');b=verify(j,DEVICES,'mef');assert a['completed']==b['completed'] and a['rejected']==b['rejected'];vals.append([a,b])
    for bad in [dict(id='bad',arrival=-1,model='DeepSeek8B',prompt=1,out=1,vram=1),dict(id='nan',arrival=float('nan'),model='DeepSeek8B',prompt=1,out=1,vram=1)]:
        try:schedule([bad],DEVICES);raise AssertionError('invalid accepted')
        except ValueError:pass
    r={pol:{k:round(statistics.mean(x[i][k] for x in vals),4) for k in vals[0][i]} for i,pol in enumerate(['rr','mef'])};r['mef_faster_runs']=sum(b['makespan']<a['makespan'] for a,b in vals);r['runs']=100
    (P/'benchmark_input.json').write_text(json.dumps({'jobs':jobs(42),'devices':DEVICES},indent=2),encoding='utf8');(P/'benchmark_results.json').write_text(json.dumps(r,indent=2),encoding='utf8');print(json.dumps(r,indent=2));print('PASS 100 seeds x 60 jobs x 2 policies, deterministic, serial, model/VRAM eligibility, exact event times, invalid inputs')
