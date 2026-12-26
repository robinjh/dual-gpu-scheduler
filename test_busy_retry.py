import io,json,urllib.error
from run_varied_live import infer_with_busy_retry,BUSY_5080
def simulate(statuses,node='5080'):
    calls=[];delays=[]
    def send(*args):
        calls.append(1);r=statuses[len(calls)-1]
        if isinstance(r,tuple):
            code,msg=r;raise urllib.error.HTTPError('http://localhost',code,'test',{},io.BytesIO(json.dumps({'error':msg}).encode()))
        return r
    result=infer_with_busy_retry(send,node,{},'',delays.append)
    return result,calls,delays
ok={'ok':True,'content':'{"answer":1}'}
a,c,d=simulate([(409,BUSY_5080),(409,BUSY_5080),ok]);assert a['status']=='completed' and a['busy_conflicts']==2 and len(c)==3 and d==[.1,.2]
a,c,d=simulate([(409,'No resident model is ready; start a model first.')]);assert a['status']=='failed' and len(c)==1
a,c,d=simulate([(502,BUSY_5080)]);assert len(c)==1
a,c,d=simulate([(409,BUSY_5080)]*4);assert a['status']=='failed' and len(c)==4
a,c,d=simulate([(409,BUSY_5080)],node='3080');assert len(c)==1
print('PASS targeted busy retry, bounded backoff, nonbusy refusal, no cross-node or uncertain error retry')


a,c,d=simulate([(409,BUSY_5080),(503,'unknown')]);assert a['ambiguous'] and len(c)==2 and d==[.1]
def timeout(*args):raise TimeoutError()
assert infer_with_busy_retry(timeout,'5080',{},'',lambda _:None)['ambiguous']
from live_dispatch import execute
import threading
active=[];lock=threading.Lock()
plan=[{'id':'a1','device':'5080'},{'id':'b1','device':'3080'},{'id':'a2','device':'5080'},{'id':'b2','device':'3080'}]
jobs={x['id']:{'prompt_text':x['id'],'max_tokens':64} for x in plan}
def callback(node,prompt,tokens):
    with lock:active.append(prompt)
    if prompt=='a1':return {'status':'failed','error':'HTTP 503','ambiguous':True}
    return {'status':'completed','content':'ok'}
r=execute(plan,jobs,callback)
assert set(active)=={'a1','b1','b2'}
assert next(x for x in r['rows'] if x['id']=='a2')['status']=='blocked' and r['completed']==2
print('PASS safe retry then ambiguity, timeout ambiguity, per-device quarantine with other GPU unaffected')
