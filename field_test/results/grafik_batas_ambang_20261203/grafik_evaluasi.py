"""Grafik lintasan evaluasi untuk naskah v12.1, berhenti tepat pada LOST pertama (tanpa data sesudah putus).
eval1.png  : RSSI, REMRSSI, dan jarak Eval 1 sampai LOST pertama.
linimasa_eval.png : trigger pertama sembilan konfigurasi pada Eval 1 dan Eval 2 sampai LOST pertama;
                    trigger sesudah LOST ditulis di tepi kanan.
ewma_vs_hf.png : EWMA referensi (0,125/0,25/4) vs Batas Ambang pada Eval 1 sampai LOST pertama dan kedipan 0 m Eval 2.
Hanya membaca data. Jalankan dari root repo:
    venv/bin/python field_test/results/grafik_bab6_potong_lost_20261201/grafik_evaluasi.py
"""
import csv, json, sys
from pathlib import Path
import numpy as np, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parents[3]; O = Path(__file__).resolve().parent / 'evaluasi'; O.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
from src.ewma import EwmaJacobson
D = ROOT / 'field_test/data'
AN = json.load(open(ROOT / 'field_test/results/validation_v2_final/anchors.json'))
TR = list(csv.DictReader(open(ROOT / 'field_test/results/validation_v2_final/per_config_session.csv')))
E1, E2 = '20261117_210914_304614', '20261118_212420_939770'
HF = dict(rssi=77.8, remrssi=73.4, snr_local=19.8, snr_remote=30.0)
CAT = dict(TARGET='#0ca30c', DINI='#e0a000', FP_NORMAL='#d03b3b', MISS='#999999', TELAT='#ec835a')
ORDER = ['A-OR', 'A-AND', 'A-MAJORITY', 'B-OR', 'B-AND', 'B-MAJORITY', 'C-OR', 'C-AND', 'C-MAJORITY']
koma = lambda x, d=1: f'{x:.{d}f}'.replace('.', ',')
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'grid.color': '#e4e3df', 'legend.frameon': False, 'savefig.facecolor': 'white'})

def load(s):
    rows = [r for r in csv.DictReader(open(D / s / 'samples.csv')) if r['valid_radio'] == '1']
    t = np.array([float(r['elapsed_s']) for r in rows]); v = {k: np.array([float(r[k]) for r in rows]) for k in HF}
    E = [json.loads(l) for l in open(D / s / 'events.jsonl') if l.strip()]
    H = [json.loads(l) for l in open(D / s / 'heartbeat_events.jsonl') if l.strip()]
    return t, v, E, H

# ---------- eval1.png ----------
a = AN[E1]; L = a['lost']; t, v, E, H = load(E1)
lh = next(h['last_heartbeat_elapsed_s'] for h in H if h['event'] == 'HEARTBEAT_LOST' and h['effective_elapsed_s'] >= a['move'])
m = t <= L
fig, ax = plt.subplots(3, 1, figsize=(10, 7.2), sharex=True, gridspec_kw=dict(height_ratios=[3, 3, 1.4]))
for axx, k, c in [(ax[0], 'rssi', '#2a78d6'), (ax[1], 'remrssi', '#eb6834')]:
    axx.plot(t[m], v[k][m], lw=0.8, color=c, label=k.upper())
    axx.axhline(HF[k], color='#0b0b0b', ls='--', lw=1, label=f'Batas Ambang {koma(HF[k])}')
    axx.axvspan(lh, L, color='#9a9a9a', alpha=0.25, lw=0, label='heartbeat terakhir → LOST')
    for x, c2, ls in [(a['move'], '#52514e', ':'), (a['t0'], '#0ca30c', '-'), (L, '#d03b3b', '-')]:
        axx.axvline(x, color=c2, ls=ls, lw=1.2)
    axx.set_ylabel(k.upper() + ' (raw)'); axx.legend(loc='center left', fontsize=8)
y = ax[0].get_ylim()[1]
ax[0].text(a['move'], y, ' mulai bergerak', fontsize=8, va='top', color='#52514e')
ax[0].text(a['t0'], y * 0.9, ' t₀ (200 m)', fontsize=8, va='top', color='#0ca30c')
ax[0].text(L, y * 0.8, f' LOST pertama\n {koma(L)} s (210 m)', fontsize=8, va='top', ha='right', color='#d03b3b')
st = [(e['elapsed_s'], e['distance_m']) for e in E if e.get('distance_m') is not None and e['elapsed_s'] <= L]
xs = [p[0] for p in st] + [L]; ys = [p[1] for p in st] + [st[-1][1]]
ax[2].step(xs, ys, where='post', color='#444444'); ax[2].set_ylabel('Jarak\nmark (m)'); ax[2].set_xlabel('Waktu sesi (s)')
ax[2].set_xlim(0, L + 5)
ax[0].set_title('Eval 1 (17 Nov 2026): RSSI, REMRSSI, dan jarak sampai LOST pertama', fontsize=11)
fig.tight_layout(); fig.savefig(O / 'eval1.png', dpi=170); plt.close(fig)

# ---------- linimasa_eval.png ----------
fig, axs = plt.subplots(2, 1, figsize=(11, 6.6))
for ax_, (nm, s) in zip(axs, [('Eval 1', E1), ('Eval 2', E2)]):
    a = AN[s]; L = a['lost']; rows = {r['config']: r for r in TR if r['session'] == s}
    ax_.axvspan(0, a['move'], color='#d03b3b', alpha=0.06, lw=0)
    ax_.axvspan(a['t0'], L, color='#0ca30c', alpha=0.12, lw=0)
    ax_.axvline(a['move'], color='#52514e', ls=':', lw=1); ax_.axvline(a['t0'], color='#0ca30c', lw=1.3); ax_.axvline(L, color='#d03b3b', lw=1.3)
    for i, c in enumerate(ORDER):
        r = rows[c]
        if r['trigger_s'] in ('', 'None'):
            ax_.text(L * 0.99, i, 'tidak terpicu', ha='right', va='center', fontsize=8, color='#777777'); continue
        x = float(r['trigger_s'])
        if x > L:
            ax_.text(L * 0.99, i, f'{r["category"]}: terpicu {koma(x - L).replace(',', '#').replace('1728', '1.728').replace('#', ',')} s sesudah LOST →', ha='right', va='center', fontsize=8, color=CAT[r['category']]); continue
        ax_.plot(x, i, 'o', ms=7, color=CAT[r['category']], mec='white', mew=0.6)
    ax_.set_yticks(range(len(ORDER))); ax_.set_yticklabels(ORDER, fontsize=8.5); ax_.set_ylim(len(ORDER) - 0.4, -0.6)
    ax_.set_xlim(0, L * 1.01)
    ax_.set_title(f'{nm}: mulai bergerak {koma(a["move"])} s, t₀ {koma(a["t0"])} s ({a["t0_m"]:.0f} m), LOST pertama {koma(L)} s ({a["lost_m"]:.0f} m)', fontsize=10, loc='left')
axs[1].set_xlabel('Waktu sesi (s). Merah muda = diam di 0 m; hijau = jendela TARGET [t₀, LOST pertama]; warna titik = kategori')
from matplotlib.lines import Line2D
fig.legend(handles=[Line2D([], [], marker='o', ls='', color=c, label=k) for k, c in CAT.items() if k != 'MISS'],
           loc='upper center', ncol=4, fontsize=9, bbox_to_anchor=(0.5, 1.0))
fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(O / 'linimasa_eval.png', dpi=170); plt.close(fig)

# ---------- ewma_vs_hf.png ----------
def trace(s):
    t, v, _, _ = load(s); e = EwmaJacobson(0.125, 0.25, 4.0); Es, th, bad = [], [], []
    for x in v['rssi']:
        r = e.update(x); Es.append(r.estimated_before); th.append(r.threshold); bad.append(r.is_bad)
    return t, v['rssi'], np.array(Es), np.array(th), np.array(bad)
fig, ax = plt.subplots(1, 2, figsize=(15, 5.4), gridspec_kw=dict(width_ratios=[2.2, 1]))
a = AN[E1]; L = a['lost']; t, x, Es, th, bad = trace(E1); m = (t > 150) & (t <= L)
ax[0].plot(t[m], x[m], color='#2a78d6', lw=0.9, label='RSSI (data)')
ax[0].plot(t[m], Es[m], color='#0b0b0b', lw=1.6, label='estimasi EWMA')
ax[0].plot(t[m], th[m], color='#eb6834', lw=1.4, ls='--', label='threshold EWMA = estimasi − 4 × deviasi')
ax[0].axhline(77.8, color='#d03b3b', lw=1.3, label='Batas Ambang RSSI 77,8')
for vv, lab, c in ((a['move'], 'mulai bergerak', '#52514e'), (a['t0'], 't₀ (200 m)', '#0ca30c'), (L, 'LOST pertama (210 m)', '#d03b3b')):
    ax[0].axvline(vv, color=c, ls=':', lw=1.1); ax[0].text(vv, 222 if vv != L else 207, (' ' + lab) if vv != L else (lab + ' '), fontsize=8.5, color=c, va='top', ha='left' if vv != L else 'right')
ax[0].annotate('Awal bergerak: RSSI turun cepat 218 → ±140;\ndeviasi membesar sehingga threshold\nikut turun → tidak BAD', xy=(282, 60), xytext=(300, 190), fontsize=9, arrowprops=dict(arrowstyle='->'))
ax[0].annotate('Sesudahnya turun pelan (±0,2 raw/s);\nestimasi ikut turun bersama RSSI,\nthreshold selalu di bawah RSSI → EWMA tidak BAD', xy=(470, 98), xytext=(450, 160), fontsize=9, arrowprops=dict(arrowstyle='->'))
ax[0].annotate('RSSI mencapai Batas Ambang\n→ B-AND/C-AND terpicu 667,8 s', xy=(668, 76), xytext=(500, 45), fontsize=9, color='#b02a2a', arrowprops=dict(arrowstyle='->', color='#b02a2a'))
ax[0].set_ylim(30, 225); ax[0].set_xlim(150, L + 3); ax[0].set_xlabel('Waktu sesi (s)'); ax[0].set_ylabel('RSSI (raw)')
ax[0].set_title('Eval 1: penurunan bertahap 0 → 210 m sampai LOST pertama', fontsize=11); ax[0].legend(loc='lower left', fontsize=8.5)
t2, x2, E2s, th2, bad2 = trace(E2); m2 = (t2 > 120) & (t2 < 160)
ax[1].plot(t2[m2], x2[m2], 'o-', color='#2a78d6', ms=3.5, lw=0.9, label='RSSI')
ax[1].plot(t2[m2], E2s[m2], color='#0b0b0b', lw=1.6, label='estimasi EWMA')
ax[1].plot(t2[m2], th2[m2], color='#eb6834', lw=1.4, ls='--', label='threshold EWMA')
k = np.where(bad2 & m2)[0]
ax[1].plot(t2[k], x2[k], 'o', ms=10, mfc='none', mec='#d03b3b', mew=2, label='EWMA BAD')
ax[1].annotate(f'kedipan satu sampel: {x2[k[0]-1]:.0f} → {x2[k[0]]:.0f}\n(threshold {koma(th2[k[0]])}) → BAD\n= alarm palsu di 0 m', xy=(t2[k[0]], x2[k[0]]), xytext=(121, 150), fontsize=9, color='#b02a2a', arrowprops=dict(arrowstyle='->', color='#b02a2a'))
ax[1].set_ylim(140, 215); ax[1].set_xlabel('Waktu sesi (s)'); ax[1].set_title('Eval 2 (18 Nov): diam di 0 m', fontsize=11); ax[1].legend(loc='lower right', fontsize=8.5)
fig.suptitle('EWMA nilai referensi (α 0,125; β 0,25; u 4) mengikuti penurunan bertahap, tetapi bereaksi pada kedipan sinyal', fontsize=11.5)
fig.tight_layout(); fig.savefig(O / 'ewma_vs_hf.png', dpi=150); plt.close(fig)
print('ok', len(k), koma(th2[k[0]], 2))
