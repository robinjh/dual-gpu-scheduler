"""Controlled synthetic batch: dry-run default, explicit --live, no model lifecycle calls."""
import argparse,json,time,urllib.request,urllib.error,urllib.parse
from scheduler import schedule
from live_dispatch import execute
DEVICES={"3080":{"vram":10240,"load":0,"rates":{"Gemma12B":[141.806,49.017]}},"5080":{"vram":16303,"load":0,"rates":{"Gemma12B":[453.889,66.563]}}}
BASE='http://127.0.0.1:3010'
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return None
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())

def request(path,body=None,csrf=None):
    headers={};data=None
    if body is not None:
        if path!='/api/action':raise ValueError('POST path denied')
        headers={'Origin':BASE,'X-HomeLab-CSRF':csrf,'Content-Type':'application/json'}
        data=json.dumps(body,ensure_ascii=False).encode()
    with OPENER.open(urllib.request.Request(BASE+path,data=data,headers=headers),timeout=90) as f:return json.load(f)

BUSY_5080="Model controller busy; retry after the current operation."

def infer_with_busy_retry(send,node,body,csrf,sleep=time.sleep):
    # A documented lock rejection is before inference starts, so retrying is safe.
    # Never replay an ambiguous timeout, non-busy 409, or a successful request.
    conflicts=0
    for delay in (0.10,0.20,0.40,None):
        try:
            res=send('/api/action',body,csrf)
        except urllib.error.HTTPError as exc:
            try:
                payload=json.loads(exc.read(8192))
            except (ValueError,TypeError,OSError):
                payload={}
            reason=payload.get('error') if isinstance(payload,dict) else None
            if exc.code==409 and node=='5080' and reason==BUSY_5080:
                conflicts+=1
                if delay is not None:
                    sleep(delay);continue
                return {'status':'failed','error':'Controller lock remained busy','http_status':409,'busy_conflicts':conflicts}
            return {'status':'failed','error':f'HTTP {exc.code} (not safe to retry)','http_status':exc.code,'busy_conflicts':conflicts,'ambiguous':exc.code>=500}
        except (urllib.error.URLError,TimeoutError,OSError,ValueError):
            return {'status':'failed','error':'Transport or response failure (execution unknown)','busy_conflicts':conflicts,'ambiguous':True}
        if not isinstance(res,dict) or res.get('ok') is not True:
            return {'status':'failed','error':'Worker returned non-success response (execution unknown)','busy_conflicts':conflicts,'ambiguous':True}
        return {'status':'completed','content':res.get('content',''),'usage':res.get('usage'),'timings':res.get('timings'),'busy_conflicts':conflicts}

from workload import make_jobs,validate_answer

def batch():
    return make_jobs(seed=42,n=12)

def run(policy,live=False):
    jobs=batch(); targets={k:v for k,v in DEVICES.items() if policy!='single' or k=='5080'}
    # Warm batch: do not estimate cold model loads or switch models.
    dev={k:{**v,'load':0} for k,v in targets.items()}
    plan=schedule(jobs,dev,'mef' if policy=='single' else policy)
    if not live:
        return {'mode':'dry-run','policy':policy,'plan':plan,'note':'No model calls; modeled times.'}
    state=request('/api/state'); nodes={r['device'] for r in plan if r.get('device')}
    if not nodes:raise RuntimeError('No eligible nodes')
    for n in nodes:
        node=state['nodes'][n];c=node['controller']; m=node.get('metrics',{})
        if not node.get('controller_fresh') or not c.get('ok') or c.get('running') is not True or c.get('busy') is not False or c.get('profile')!='Gemma12B' or not (c.get('ready') or c.get('healthy')):
            raise RuntimeError(f'{n}: manually start Gemma12B and wait for fresh idle status in HL Monitor. No models started by this script.')
        if m.get('gpu_stale') or m.get('gpu',100)>20:raise RuntimeError(f'{n}: GPU busy or telemetry stale; no live dispatch')
    def infer(n,p,t):
        if n not in nodes or t<64 or t>256:raise ValueError('invalid dispatch')
        body={'node':n,'op':'infer','task':p,'context':'','tokens':t}
        return infer_with_busy_retry(request,n,body,state['csrf'])
    result=execute(plan,jobs,infer)
    expected={j['id']:j['expected'] for j in jobs}
    for row in result['rows']:
        row['correct']=validate_answer((row.get('result') or {}).get('content',''),expected[row['id']])
    result['correct']=sum(x['correct'] for x in result['rows'])
    result['busy_conflicts']=sum((x.get('result') or {}).get('busy_conflicts',0) for x in result['rows'])
    return {'mode':'actual varied warm synthetic batch','policy':policy,**result}
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--policy',choices=['rr','mef','single'],default='mef');ap.add_argument('--live',action='store_true');ap.add_argument('--hub-url',default=BASE,help='Explicit compatible owner-controlled hub base URL; used only with --live');a=ap.parse_args();u=urllib.parse.urlsplit(a.hub_url)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:ap.error('Invalid hub base URL')
    BASE=a.hub_url.rstrip('/');print(json.dumps(run(a.policy,a.live),indent=2,ensure_ascii=False))
