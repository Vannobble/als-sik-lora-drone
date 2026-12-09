import csv, json, sys, numpy as np
D='/home/raspi/skripsi/field_test/data/'
RUNS=[('1','20261116_193158_003208'),('2','20261116_203018_895149'),('3','20261116_211914_807600')]
IND=['rssi','remrssi','snr_local','snr_remote']
def load(s):
    S=[r for r in csv.DictReader(open(D+s+'/samples.csv')) if r['valid_radio']=='1']
    for r in S:
        r['t']=float(r['elapsed_s'])
        for k in IND: r[k]=float(r[k]) if r[k] not in ('',None) else np.nan
    H=[json.loads(l) for l in open(D+s+'/heartbeat_events.jsonl')]
    lost=[h for h in H if h['event']=='HEARTBEAT_LOST']
    rec={h['loss_episode']:h for h in H if h['event']=='HEARTBEAT_RECOVERED'}
    eps=[]
    for l in lost:
        e=l['loss_episode']; r=rec.get(e)
        end=r['elapsed_s'] if r else None
        eps.append(dict(ep=e,last_hb=l['last_heartbeat_elapsed_s'],lost=l['effective_elapsed_s'],
            rec=end,gap=(r['heartbeat_gap_s'] if r else None)))
    return S,eps
def win(S,lh,w=10): return [r for r in S if lh-w<=r['t']<=lh]
def p95(rows,excl0=False):
    out={}
    for k in IND:
        v=[r[k] for r in rows if not np.isnan(r[k]) and not (excl0 and k in('remrssi','snr_remote') and r['remrssi']==0)]
        out[k]=round(float(np.percentile(v,95)),2) if v else None
        out['n_'+k]=len(v)
    return out
pool={'longest':[],'first':[],'all':[]}
res={}
for name,s in RUNS:
    S,eps=load(s)
    L=max(eps,key=lambda e:e['gap'] or 0); F=eps[0]
    wl=win(S,L['last_hb']); wf=win(S,F['last_hb'])
    wa=[r for e in eps for r in win(S,e['last_hb'])]
    # dedupe
    seen=set(); wa=[r for r in wa if not (r['t'] in seen or seen.add(r['t']))]
    pool['longest']+=wl; pool['first']+=wf; pool['all']+=wa
    # prior hb gap check: was the window itself inside an earlier outage?
    prev=[e for e in eps if e['rec'] and e['rec']<=L['last_hb'] and e['rec']>L['last_hb']-10]
    res[name]=dict(session=s,n_eps=len(eps),first=F,longest=L,
        longest_p95=p95(wl),longest_n=len(wl),longest_rem0=sum(r['remrssi']==0 for r in wl),
        longest_p95_no0=p95(wl,True),overlaps_prev_recovery=[e['ep'] for e in prev],
        first_p95=p95(wf),first_n=len(wf),all_p95=p95(wa),all_n=len(wa),
        all_rem0=sum(r['remrssi']==0 for r in wa))
    print('== run',name,s,'episodes',len(eps))
    print(' first',F); print(' longest',L,'overlap-prev-recovery',[e['ep'] for e in prev])
    print(' longest win n',len(wl),'rem0',res[name]['longest_rem0'],[ (round(r['t'],1),r['rssi'],r['remrssi'],r['snr_local'],r['snr_remote']) for r in wl])
    print(' P95 longest',res[name]['longest_p95']); print(' P95 longest excl rem0',res[name]['longest_p95_no0'])
    print(' P95 first n',len(wf),res[name]['first_p95'])
    print(' P95 all-episodes n',len(wa),'rem0',res[name]['all_rem0'],res[name]['all_p95'])
print('== GABUNGAN')
for k,v in pool.items():
    print(k,'n',len(v),'rem0',sum(r['remrssi']==0 for r in v),p95(v),'excl0',p95(v,True))
res['pooled']={k:dict(n=len(v),p95=p95(v),p95_excl_rem0=p95(v,True)) for k,v in pool.items()}
json.dump(res,open(sys.argv[1],'w'),indent=1,default=str)
