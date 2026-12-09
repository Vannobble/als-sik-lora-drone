"""Gambar Batas Ambang (P95) per percobaan pengembangan dan gabungan 25 sampel, dari contoh_hitung_20261201/hf.json.
Pengganti hf.png (grafik_final_20261119/07_hard_floor_HF-OPS-002.png) dengan istilah Batas Ambang; angka sama."""
import json, sys
from pathlib import Path
import numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
H = Path(__file__).resolve().parent
sys.path.insert(0, str(H.parent)); import palet_grafik as P  # noqa
d = json.loads((H.parent / 'contoh_hitung_20261201/hf.json').read_text())
IND = ['RSSI', 'REMRSSI', 'SNR lokal', 'SNR remote']
p95 = lambda v: float(np.percentile(v, 95))  # linear = definisi ke-7 Hyndman & Fan (1996)
koma = lambda x: f'{x:.1f}'.replace('.', ',')
runs = [[r[1 + i] for r in run['rows']] for run in d['runs'] for i in range(4)]
plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False, 'axes.grid': True, 'axes.grid.axis': 'y', 'axes.axisbelow': True, 'grid.color': '#e4e3df'})
fig, ax = plt.subplots(1, 4, figsize=(14, 3.9))
pool_all = []
for i, nm in enumerate(IND):
    vals = [[r[1 + i] for r in run['rows']] for run in d['runs']]
    pool = sum(vals, []); pool_all.append(len(pool))
    ys = [p95(v) for v in vals] + [p95(pool)]
    col = ['#2a78d6'] * 3 + ['#e8693a']
    b = ax[i].bar(['Perc. 1', 'Perc. 2', 'Perc. 3', 'Gabungan'], ys, color=col, width=0.62)
    for rect, y in zip(b, ys):
        ax[i].text(rect.get_x() + rect.get_width() / 2, y, koma(y), ha='center', va='bottom', fontsize=9)
    ax[i].set_title(nm, loc='left'); ax[i].set_ylim(0, max(ys) * 1.18); ax[i].tick_params(axis='x', labelsize=8.5)
ax[0].set_ylabel('P95 (raw)')
n = '/'.join(str(len(run['rows'])) for run in d['runs'])
fig.text(0.01, 0.005, f'n = {n} sampel per percobaan, gabungan {pool_all[0]} sampel. Batas Ambang = P95 sampel gabungan (HF-OPS-002), bukan rata-rata P95 per percobaan.', fontsize=8.5, color='#555')
fig.tight_layout(rect=(0, 0.04, 1, 1)); fig.savefig(H / 'batas_ambang.png', dpi=170, facecolor='white')
print('ok', [round(p95(sum([[r[1+i] for r in run['rows']] for run in d['runs']], [])), 2) for i in range(4)])
