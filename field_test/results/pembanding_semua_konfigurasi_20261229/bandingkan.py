"""Tabel B.4: pembanding konfigurasi pada seluruh uji skenario 25-29 November (trial 209-242).
Jalankan dari root repo: python field_test/results/pembanding_semua_konfigurasi_20261229/bandingkan.py"""
import json,csv,sys,glob,os,re
sys.path[:0]=['.','field_test']
from pathlib import Path
from src.evaluator import AlsEvaluator,PARAMETERS
from als_live import load_locked_config
f=lambda s: None if s.strip() in('–','') else float(s.replace(',','.'))
B={}
for l in open('field_test/results/pembanding_semua_konfigurasi_20261229/tabel_b3_naskah.txt'):
    m=re.match(r'\| (2\d\d) \| 2[589] Nov \| ([^|]+)\| ([^|]+)\| ([^|]+)\| ([^|]+)\|',l)
    if m: B[int(m[1])]=(f(m[2]),f(m[3]),f(m[4]),m[5].strip())
def jl(p):
    o=[]
    if os.path.exists(p):
        for x in open(p,errors='replace'):
            try:o.append(json.loads(x))
            except ValueError:pass
    return o
C=['A-AND','B-OR','B-MAJORITY','B-AND','C-AND','C-MAJORITY','RSSI']
T={c:dict(diam=0,tanpaLOST=0,telat=0,miss=0,sebelumLOST=0,sebelumHB=0,sebelumMark=0) for c in C}
seen=set();lead={c:[] for c in C}
# 25 Nov: trial 209 (Jarak), satu-satunya uji skenario hari itu; trial lain disaring oleh tabel
for d in sorted(glob.glob('field_test/data/2026112[589]_*')):
    ev=jl(d+'/als_live.jsonl'); st=next((e for e in ev if e['event']=='START'),{}); a=next((e for e in ev if e['event']=='ARMED'),None)
    tr=st.get('lora_trial')
    if tr not in B or B[tr][0] is None: continue
    if not a: print('no ARMED',tr,d);continue
    mv,tc,L,cat=B[tr]; seen.add(tr); con=a.get('connected_elapsed_s') or 0; base=a['base_elapsed_s']
    rows=[r for r in csv.DictReader(open(d+'/samples.csv')) if r['valid_radio']=='1' and float(r['elapsed_s'])>=con]
    o=[]
    for c in C:
        t=None
        if c=='RSSI': t=next((float(r['elapsed_s']) for r in rows if float(r['elapsed_s'])>=base and float(r['rssi'])<=77.8),None)
        else:
            kw,_=load_locked_config(Path('field_test/parameter_als_v2.json'),c,'sik433-v2')
            if c[0] in'AC': kw['beta']=.10
            e=AlsEvaluator(**kw)
            for r in rows:
                x=float(r['elapsed_s'])
                if e.evaluate({p:float(r[p]) for p in PARAMETERS},armed=x>=base).first_trigger: t=x;break
        k=T[c]
        if t is not None and t<a['move_elapsed_s']: k['diam']+=1;s='diam'
        elif L is None: s='-' if t is None else 'noLOST'; k['tanpaLOST']+=t is not None
        elif t is None: k['miss']+=1;s='MISS'
        elif t>=L+.05: k['telat']+=1;s='telat'
        else: k['sebelumLOST']+=1;k['sebelumHB']+=t<L-5;lead[c].append(round(L-t,1));s=f'{L-t:.1f}'
        o.append(s)
    print(tr,L,*o,sep='\t')
print('tidak ketemu',[k for k in B if B[k][0] is not None and k not in seen],'n',len(seen),'LOST',sum(B[k][2] is not None for k in seen))
print('kolom',C)
for c in C: print(c,T[c],sorted(lead[c]))
