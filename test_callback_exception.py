from live_dispatch import execute
plan=[{'id':'a1','device':'5080'},{'id':'b1','device':'3080'}, {'id':'a2','device':'5080'},{'id':'b2','device':'3080'}]
jobs={x['id']:{'prompt_text':x['id'],'max_tokens':64} for x in plan}
calls=[]
def infer(node,prompt,tokens):
    calls.append(prompt)
    if prompt=='a1': raise TimeoutError('mock transport lost')
    return {'status':'completed'}
result=execute(plan,jobs,infer)
statuses={r['id']:r['status'] for r in result['rows']}
print('statuses=',statuses,'calls=',sorted(calls))
assert statuses=={'a1':'error','b1':'completed','a2':'blocked','b2':'completed'}
assert sorted(calls)==['a1','b1','b2']
assert result['completed']==2
print('PASS callback exception quarantines only its own device')
