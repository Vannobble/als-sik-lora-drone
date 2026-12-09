import csv,json
D='/home/raspi/skripsi/field_test/data/'
F={'longest':dict(rssi=73.0,remrssi=62.0,snr_local=16.75,snr_remote=29.0),'first':dict(rssi=77.8,remrssi=73.4,snr_local=19.8,snr_remote=30.0)}
for s in ['20261116_193158_003208','20261116_203018_895149','20261116_211914_807600']:
    S=[r for r in csv.DictReader(open(D+s+'/samples.csv'))]
    H=[json.loads(l) for l in open(D+s+'/heartbeat_events.jsonl')]
    fl=min(h['effective_elapsed_s']-5 for h in H if h['event']=='HEARTBEAT_LOST')  # last hb before first lost
    pre=[r for r in S if float(r['elapsed_s'])<fl-10]
    far=[r for r in pre if float(r['rssi'])<120]  # pre-LOST jauh (>=200 m approx)
    for nm,f in F.items():
        def bad(r): return [float(r[k])<=v for k,v in f.items()]
        for lab,grp in (('preLOST_all',pre),('preLOST_rssi<120',far)):
            b=[bad(r) for r in grp]
            print(s[-13:],nm,lab,'n',len(grp),'OR',sum(any(x) for x in b),'AND',sum(all(x) for x in b),'MAJ',sum(sum(x)>=3 for x in b))
