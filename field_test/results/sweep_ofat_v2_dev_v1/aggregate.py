"""Ringkas sweep OFAT v2: FP di normal-eval 0 m, trigger dini (< t0), target [t0, LOST), miss."""
import csv, json, collections, sys
R = 'field_test/results/sweep_ofat_v2_dev_v1/'
# t_move: akhir blok dekat awal; t0: mulai hold titik terakhir sebelum titik LOST pertama (usulan, bukan label critical)
S = {'20261116_193158_003208': dict(base=52.827, move=106.1, t0=758.9, t0_m=225, lost=812.339),
     '20261116_203018_895149': dict(base=118.390, move=231.4, t0=553.5, t0_m=210, lost=693.621),
     '20261116_211914_807600': dict(base=72.563, move=142.5, t0=379.2, t0_m=200, lost=498.646)}
rows = []
for s, m in S.items():
    cfg = json.load(open(R + s + '/replay.json'))['configs']
    for r in csv.DictReader(open(R + s + '/summary.csv')):
        c = cfg[int(r['config'])]
        t = float(r['first_trigger_elapsed_s']) if r['first_trigger_elapsed_s'] else None
        if t is None: cat = 'MISS'
        elif t < m['move']: cat = 'FP_NORMAL'
        elif t < m['t0']: cat = 'DINI'
        elif t < m['lost']: cat = 'TARGET'
        else: cat = 'TELAT'
        rows.append(dict(session=s, mode=c['mode'], comb=c['combination'], alpha=c['alpha'], beta=c['beta'], u=c['u'],
                         trigger_s=t, cat=cat, det_lat=(t - m['t0']) if t else None,
                         lead_to_lost=(m['lost'] - t) if t else None, dist=r['trigger_distance_m'], hb=r['trigger_heartbeat_status']))
with open(R + 'per_config_session.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
g = collections.defaultdict(list)
for r in rows: g[(r['mode'], r['comb'], r['alpha'], r['beta'], r['u'])].append(r)
# dedupe B (EWMA tidak berpengaruh)
out = []
for k, v in g.items():
    if k[0] == 'B' and (k[2], k[3], k[4]) != (0.125, 0.25, 4.0): continue
    cats = collections.Counter(r['cat'] for r in v)
    out.append(dict(mode=k[0], comb=k[1], alpha=k[2], beta=k[3], u=k[4], target=cats['TARGET'], dini=cats['DINI'],
                    fp=cats['FP_NORMAL'], miss=cats['MISS'], telat=cats['TELAT'],
                    det_lat=[round(r['det_lat'], 1) if r['det_lat'] is not None else None for r in sorted(v, key=lambda r: r['session'])]))
out.sort(key=lambda o: (-o['target'], o['fp'], o['dini'], o['miss']))
with open(R + 'ranking.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, out[0].keys()); w.writeheader(); w.writerows(out)
for o in out: print(o)

# Pilih alpha/beta/u terbaik per mode x voting (aturan leksikografis, lihat REPORT.md)
def key(o):
    lat = [abs(x) for x in o['det_lat'] if x is not None]
    return (o['fp'], o['miss'], -o['target'], o['dini'], sum(lat) / len(lat) if lat else 1e9)
best = {}
for o in out:
    k = (o['mode'], o['comb'])
    if k not in best or key(o) < key(best[k]): best[k] = o
print('\n== TERPILIH per mode x voting')
for k in sorted(best): print(k, best[k])
json.dump({f'{k[0]}-{k[1]}': v for k, v in best.items()}, open(R + 'selected_per_mode_comb.json', 'w'), indent=1)
