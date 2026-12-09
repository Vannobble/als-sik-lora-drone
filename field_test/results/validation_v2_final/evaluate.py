"""Evaluasi validasi sik433-v2 secara mekanis menurut VAL-PROT-001 (field_test/validation_protocol_v2.json).
Pemakaian:  venv/bin/python field_test/results/validation_v2_final/evaluate.py [--check-dev]
Menghitung warm-up, LOST pertama, t0 dari events/heartbeat (tanpa RSSI), menjalankan replay
rekaman penuh, lalu mengategorikan trigger pertama konfigurasi PARAM-OPS-001. Data mentah tidak diubah."""
import csv, json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FT = ROOT / 'field_test'
OUT = Path(__file__).resolve().parent
PROT = json.load(open(FT / 'validation_protocol_v2.json'))


def jl(p):
    return [json.loads(l) for l in open(p) if l.strip()]


def anchors(session):
    d = FT / 'data' / session
    hb = jl(d / 'heartbeat_events.jsonl')
    marks = sorted(jl(d / 'events.jsonl'), key=lambda e: e['elapsed_s'])
    con = next(e['elapsed_s'] for e in hb if e['event'] == 'HEARTBEAT_CONNECTED')
    move = next(e['elapsed_s'] for e in marks if e['phase'] == 'move')
    rf = [float(r['elapsed_s']) for r in csv.DictReader(open(d / 'samples.csv'))
          if r['valid_radio'] == '1' and con <= float(r['elapsed_s']) < move]
    base = rf[len(rf) // 2]
    lost_ev = next((e for e in hb if e['event'] == 'HEARTBEAT_LOST' and e['effective_elapsed_s'] >= move), None)
    if lost_ev is None:
        return dict(connected=con, move=move, warmup_n=len(rf), base=base, lost=None, lost_m=None, t0=None, t0_m=None)
    lost = lost_ev['effective_elapsed_s']
    last = [e for e in marks if e['elapsed_s'] <= lost][-1]
    if last['phase'] == 'hold':
        lost_m = last['distance_m']
    else:  # sedang menuju titik berikutnya
        nxt = next((e for e in marks if e['elapsed_s'] > lost and e['phase'] == 'hold'), None)
        lost_m = nxt['distance_m'] if nxt else None
    prev = [e for e in marks if e['phase'] == 'hold' and e['elapsed_s'] < lost and e['distance_m'] != lost_m]
    t0, t0_m = (prev[-1]['elapsed_s'], prev[-1]['distance_m']) if prev else (None, None)
    return dict(connected=con, move=move, warmup_n=len(rf), base=base, lost=lost, lost_m=lost_m, t0=t0, t0_m=t0_m)


def category(t, a):
    if t is None: return 'MISS'
    if t < a['move']: return 'FP_NORMAL'
    if a['lost'] is None: return 'NO_LOST'
    if t < a['t0']: return 'DINI'
    if t < a['lost']: return 'TARGET'
    return 'TELAT'


def run(session, a):
    out = OUT / session
    if not (out / 'summary.csv').exists():
        subprocess.run([str(ROOT / 'venv/bin/python'), str(FT / 'field_test.py'), 'replay', str(FT / 'data' / session),
                        '--outdir', str(out), '--modes', 'A', 'B', 'C', '--combinations', 'OR', 'AND', 'MAJORITY',
                        '--sweep', '--floors', str(FT / 'hard_floor_operasional_v2.json'),
                        '--baseline-seconds', repr(a['base'])], check=True, stdout=subprocess.DEVNULL)
    cfg = json.load(open(out / 'replay.json'))['configs']
    summ = list(csv.DictReader(open(out / 'summary.csv')))
    rows = []
    for name, p in json.load(open(FT / 'parameter_als_v2.json'))['configurations'].items():
        al, be, u = p.get('alpha', 0.125), p.get('beta', 0.25), p.get('u', 4.0)
        i = next(i for i, c in enumerate(cfg) if c['mode'] == p['mode'] and c['combination'] == p['combination']
                 and abs(c['alpha'] - al) < 1e-9 and abs(c['beta'] - be) < 1e-9 and abs(c['u'] - u) < 1e-9)
        t = float(summ[i]['first_trigger_elapsed_s']) if summ[i]['first_trigger_elapsed_s'] else None
        rows.append(dict(session=session, config=name, trigger_s=None if t is None else round(t, 2),
                         category=category(t, a),
                         t_minus_t0_s=None if t is None or a['t0'] is None else round(t - a['t0'], 1),
                         lead_to_lost_s=None if t is None or a['lost'] is None else round(a['lost'] - t, 1),
                         hb_at_trigger=summ[i]['trigger_heartbeat_status'] or None))
    return rows


if __name__ == '__main__':
    if '--check-dev' in sys.argv:  # reproduksi T0-ANN-001 dan baseline run pengembangan
        for s in PROT['development_check']:
            print(s, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in anchors(s).items()})
        sys.exit()
    used = [s['session'] for s in PROT['validation_sessions'] if s['status'] == 'used']
    allrows, anc = [], {}
    for s in used:
        anc[s] = anchors(s)
        allrows += run(s, anc[s])
    json.dump(anc, open(OUT / 'anchors.json', 'w'), indent=1)
    with open(OUT / 'per_config_session.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, allrows[0].keys()); w.writeheader(); w.writerows(allrows)
    for s, a in anc.items(): print(s, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in a.items()})
    for r in allrows: print(r)
