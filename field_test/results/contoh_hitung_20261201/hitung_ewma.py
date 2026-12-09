"""Jejak EWMA Jacobson trial 242 (C-AND, alpha .125 beta .10 u 4) di sekitar trigger; data mentah hanya dibaca."""
import csv, json, sys
sys.path.insert(0, '/home/raspi/skripsi')
from src.ewma import EwmaJacobson
S = '/home/raspi/skripsi/field_test/data/20261129_214413_474622/samples.csv'
IND = ['rssi', 'remrssi', 'snr_local', 'snr_remote']
FL = {'rssi': 77.8, 'remrssi': 73.4, 'snr_local': 19.8, 'snr_remote': 30.0}
E = {k: EwmaJacobson(0.125, 0.10, 4.0) for k in IND}
rows = []
for r in csv.DictReader(open(S)):
    if r['valid_radio'] != '1':
        continue
    t = float(r['elapsed_s']); rec = {'t': round(t, 2)}
    for k in IND:
        x = float(r[k]); res = E[k].update(x)
        rec[k] = dict(x=x, E_prev=res.estimated_before, D_prev=res.deviation_before, err=x - res.estimated_before,
                      E=res.estimated, D=res.deviation, thr=res.threshold, ewma_bad=res.is_bad, hf_bad=x <= FL[k])
    rows.append(rec)
sel = [r for r in rows if 60 <= r['t'] <= 70.5]
json.dump(sel, open('/home/raspi/skripsi/field_test/results/contoh_hitung_20261201/ewma242.json', 'w'), indent=1)
for r in sel:
    print(r['t'], ' | '.join(f"{k[:6]} x={v['x']:.0f} Ep={v['E_prev']:.4f} Dp={v['D_prev']:.4f} err={v['err']:.4f} E={v['E']:.4f} D={v['D']:.4f} thr={v['thr']:.2f} {'B' if v['ewma_bad'] else '-'}" for k, v in r.items() if k != 't'))
