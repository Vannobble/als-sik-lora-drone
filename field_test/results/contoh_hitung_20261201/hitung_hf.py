"""Contoh perhitungan manual Hard Floor HF-OPS-002 (data mentah hanya dibaca)."""
import csv, json, numpy as np
D='/home/raspi/skripsi/field_test/data/'
RUNS=[('Percobaan 1','20261116_193158_003208'),('Percobaan 2','20261116_203018_895149'),('Percobaan 3','20261116_211914_807600')]
IND=['rssi','remrssi','snr_local','snr_remote']
out={'runs':[],'pooled':{}}
pool=[]
for name,s in RUNS:
    S=[r for r in csv.DictReader(open(D+s+'/samples.csv')) if r['valid_radio']=='1']
    H=[json.loads(l) for l in open(D+s+'/heartbeat_events.jsonl')]
    F=[h for h in H if h['event']=='HEARTBEAT_LOST'][0]
    lh=F['last_heartbeat_elapsed_s']
    w=[r for r in S if lh-10<=float(r['elapsed_s'])<=lh]
    rows=[[round(float(r['elapsed_s']),2)]+[float(r[k]) for k in IND] for r in w]
    out['runs'].append(dict(name=name,session=s,last_hb=lh,lost=F['effective_elapsed_s'],rows=rows))
    pool+=rows
for i,k in enumerate(IND):
    v=sorted(r[i+1] for r in pool); n=len(v); pos=0.95*(n-1); lo=int(pos); fr=pos-lo
    out['pooled'][k]=dict(sorted=v,n=n,pos=pos,lo=lo,frac=round(fr,4),x_lo=v[lo],x_hi=v[lo+1],
        p95=v[lo]+fr*(v[lo+1]-v[lo]),np=float(np.percentile(v,95)))
json.dump(out,open('/home/raspi/skripsi/field_test/results/contoh_hitung_20261201/hf.json','w'),indent=1)
for r in out['runs']: print(r['name'],r['last_hb'],r['lost'],len(r['rows']),r['rows'])
for k,v in out['pooled'].items(): print(k,v)
