"""Status EWMA dan Hard Floor trial 231 pada sampel trigger (data mentah hanya dibaca)."""
import csv, json, sys
sys.path.insert(0, '/home/raspi/skripsi')
from src.ewma import EwmaJacobson
S = '/home/raspi/skripsi/field_test/data/20261128_213513_034404/'
IND = ['rssi', 'remrssi', 'snr_local', 'snr_remote']
FL = {'rssi': 77.8, 'remrssi': 73.4, 'snr_local': 19.8, 'snr_remote': 30.0}
E = {k: EwmaJacobson(0.125, 0.10, 4.0) for k in IND}
out = []
for r in csv.DictReader(open(S + 'samples.csv')):
    if r['valid_radio'] != '1':
        continue
    t = float(r['elapsed_s']); rec = {'t': round(t, 2)}
    for k in IND:
        x = float(r[k]); res = E[k].update(x)
        rec[k] = dict(x=x, thr=round(res.threshold, 2), ewma_bad=res.is_bad, hf_bad=x <= FL[k])
    if 266 <= t <= 271.3:
        out.append(rec)
json.dump(out, open('/home/raspi/skripsi/field_test/results/contoh_hitung_20261201/hf231.json', 'w'), indent=1)
for r in out:
    print(r['t'], ' | '.join(f"{k[:6]} {v['x']:.0f} thr={v['thr']} E{'B' if v['ewma_bad'] else '-'} H{'B' if v['hf_bad'] else '-'}" for k, v in r.items() if k != 't'))
