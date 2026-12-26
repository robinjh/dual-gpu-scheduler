import json,re,random
from pathlib import Path
from workload import make_jobs,validate_answer
P=Path(__file__).resolve().parent

def independent(p):
 if p.startswith('Compute '):
  a,b,c=map(int,re.search(r'\((\d+) \+ (\d+) - (\d+)\)',p).groups());return a+b-c
 if p.startswith('Sort ascending'):return sorted(json.loads(re.search(r'\[[0-9, ]+\]',p)[0]))
 if p.startswith('Count unique'):return len(set(p.split('Items: ')[1].split('\n')[0].split(', ')))
 if p.startswith('Sum these integers'):return sum(map(int,p.split('Numbers: ')[1].split('\n')[0].split(', ')))
 q,*lines=p.splitlines(); rows=[x.split(',') for x in lines[1:-1]]
 if q.startswith('What is integer val for id '):target=re.search(r'R\d+',q)[0];return int(next(x[2] for x in rows if x[0]==target))
 if q.startswith('How many rows have tag '):target=re.search(r'tag ([A-Z]{2})',q)[1];return sum(x[1]==target for x in rows)
 raise ValueError('unknown synthetic problem')
for seed in range(50):
 j=make_jobs(seed,12);assert j==make_jobs(seed,12) and len({x['id'] for x in j})==12
 for x in j:
  assert independent(x['prompt_text'])==x['expected']['answer'];assert 0<len(x['prompt_text'])<4000 and x['max_tokens']==128;assert validate_answer(json.dumps(x['expected']),x['expected']);assert not validate_answer('not JSON',x['expected'])
assert not validate_answer('{"answer":true}',{'answer':1})
j=make_jobs(42,12);(P/'workload_seed42.json').write_text(json.dumps(j,indent=2),encoding='utf8');print('PASS 600 independently checked deterministic synthetic problems');print('Estimated min/max input tokens',min(x['prompt'] for x in j),max(x['prompt'] for x in j))
