import csv,json,numpy as np
D='/home/raspi/skripsi/field_test/data/'
s='20261116_211914_807600'
S=[r for r in csv.DictReader(open(D+s+'/samples.csv'))]
for r in S: r['t']=float(r['elapsed_s'])
E=[json.loads(l) for l in open(D+s+'/events.jsonl')]
H=[json.loads(l) for l in open(D+s+'/heartbeat_events.jsonl')]
print('hold medians run3 (mulai 3 s sesudah mark):')
for i,e in enumerate(E):
    if e['phase']!='hold': continue
    end=E[i+1]['elapsed_s'] if i+1<len(E) else 1e9
    seg=[r for r in S if e['elapsed_s']+3<=r['t']<end]
    if not seg: continue
    m=lambda k: np.median([float(r[k]) for r in seg])
    print(f"{e['distance_m']:5.0f} m t={e['elapsed_s']:7.1f}-{min(end,2528):7.1f} n={len(seg):3d} RSSI {m('rssi'):5.1f} REM {m('remrssi'):5.1f} SNRl {m('snr_local'):5.1f} REMSNR {m('snr_remote'):5.1f} lost_in={sum(1 for h in H if h['event']=='HEARTBEAT_LOST' and e['elapsed_s']<=h['elapsed_s']<end)}")
rec=[h for h in H if h['event']=='HEARTBEAT_RECOVERED']
print('ep16/17:',[ (h['loss_episode'],round(h['elapsed_s'],1),round(h.get('outage_after_timeout_s',0),1)) for h in rec if h['loss_episode'] in (15,16,17)])
print('rxerrors first/last',S[0]['rxerrors'],S[-1]['rxerrors'])
print('remrssi0 count',sum(float(r['remrssi'])==0 for r in S))
long=sorted(rec,key=lambda h:-h['outage_after_timeout_s'])[:4]
print('top outages',[(h['loss_episode'],round(h['elapsed_s']-h['heartbeat_gap_s'],1),round(h['elapsed_s'],1),round(h['heartbeat_gap_s'],1)) for h in long])
