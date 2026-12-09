"""Grafik hasil Bab 6 (PG-118/119): set final 4 trial, tanpa data recovery.

EWMA      : trial 242, 236 — turun lift lantai 9 -> 1 (29 Nov 2026), UAV dipegang orang.
Batas Ambang: trial 231, 227 — jalan kaki di luar, sinyal terhalang gedung (28 Nov 2026);
            trial 209 — jalan kaki menjauh tanpa halangan (UJT-001, 25 Nov 2026), PG-119 opsi (c).

Turunan grafik_bab6_20261201 untuk naskah v12.1: grafik BERHENTI TEPAT pada LOST pertama sesudah mark
skenario (tidak ada data sesudah putus; keputusan pengguna 1 Des 2026). Replay sembilan konfigurasi dan
statistik tetap memakai data sampai LOST + 10 s (sama dengan ringkasan lama) agar trigger sesudah LOST
tetap tercatat; di linimasa trigger tersebut ditandai di tepi kanan. Penyebab trigger dihitung ulang dengan
`trigger_cause` (rekaman 28 Nov belum mencatatnya live); waktu trigger replay diperiksa = live.
Per trial: 01 empat indikator, 02 detail trigger, 05 sembilan konfigurasi, 08 LoRa vs SiK (bila CSV ada).
Hanya membaca data. Jalankan dari root repo:
    venv/bin/python field_test/results/grafik_bab6_potong_lost_20261201/buat_grafik.py
"""
import csv
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUTROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "field_test"))
from ewma import EwmaJacobson  # noqa: E402
from src.evaluator import AlsEvaluator, PARAMETERS  # noqa: E402
from als_live import load_locked_config, trigger_cause  # noqa: E402

POTONG_S = 0.0  # grafik berhenti tepat saat LOST dinyatakan
POTONG_REPLAY_S = 10.0  # data untuk replay/statistik (sama dengan grafik_bab6_20261201)
LIFT = dict(skenario="Turun lift lantai 9 → 1", tanggal="29 Nov 2026", mark="lift mulai turun (lantai 9)",
            mulai="mulai bergerak")
JALAN = dict(skenario="Jalan kaki, sinyal terhalang gedung", tanggal="28 Nov 2026",
             mark="mulai terhalang gedung", mulai="mulai jalan")
RUNS = [
    {"trial": 242, "sesi": "20261129_214413_474622", "jenis": "EWMA", "kunci": "gedung",
     "rx": "logs/uji_gedung_20261129/rx_uji2_runtestesTESputuslewatgedungffix3.csv", **LIFT},
    {"trial": 236, "sesi": "20261129_212616_583749", "jenis": "EWMA", "kunci": "gedung",
     "rx": "logs/uji_gedung_20261129/rx_uji2_runtestesTESputuslewatgedungf4.csv", **LIFT},
    {"trial": 231, "sesi": "20261128_213513_034404", "jenis": "Batas Ambang", "kunci": "lewat gedung", "rx": None,
     **JALAN},
    {"trial": 227, "sesi": "20261128_211639_851025", "jenis": "Batas Ambang", "kunci": "lewat gedung",
     "rx": "logs/uji_gedung_20261128/rx_uji2_runtestesTESputuslewatgedung3.csv", **JALAN},
    {"trial": 209, "sesi": "20261125_213638_158716", "jenis": "Batas Ambang", "kunci": "mulai bergerak",
     "rx": "logs/uji2_20261125/ujt_trial209/rx_uji2_runtesfixjalancepat.csv",
     "skenario": "Jalan kaki menjauh tanpa halangan gedung (UJT-001)", "tanggal": "25 Nov 2026",
     "mark": "mulai jalan menjauh", "mulai": "mulai jalan"},
]
PARAM_FILE = ROOT / "field_test/parameter_als_v2.json"
PARAM = json.loads(PARAM_FILE.read_text())["configurations"]["C-AND"]
HF = json.loads((ROOT / "field_test/hard_floor_operasional_v2.json").read_text())["floors"]
IND = [("rssi", "RSSI"), ("remrssi", "REMRSSI"), ("snr_local", "SNR lokal"), ("snr_remote", "SNR remote")]
CFG = ["A-OR", "A-AND", "A-MAJORITY", "B-OR", "B-AND", "B-MAJORITY", "C-OR", "C-AND", "C-MAJORITY"]

sys.path.insert(0, str(ROOT / "field_test/results"))
import palet_grafik as P  # noqa: E402  palet baku semua grafik uji

C_SIG, C_EWMA, C_TRIG, C_LORA = P.SIK_RSSI, P.EWMA, P.TRIG, P.LORA
C_RED, C_LOST, C_TXT, C_SEC, C_GRID, C_WU = P.PUTUS, P.LOST, P.TXT, P.SEC, P.GRID, P.WARMUP
C_GED = P.KEJADIAN
LS_GED = (0, (3, 1, 1, 1))
BOX = dict(facecolor="white", edgecolor="none", pad=1, alpha=0.9)


def koma(x, d=1):
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".").replace("-", "−")


def fmt_id(x, _=None):
    return f"{x:,.0f}".replace(",", ".")


def style(ax):
    ax.grid(axis="y", color=C_GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(C_SEC)
    ax.tick_params(colors=C_SEC, labelsize=8)
    ax.xaxis.set_major_formatter(FuncFormatter(fmt_id))


def load(run, potong=POTONG_S):
    d = ROOT / "field_test/data" / run["sesi"]
    live = [json.loads(l) for l in open(d / "als_live.jsonl") if l.strip()]
    armed = next(e for e in live if e["event"] == "ARMED")
    trig = next(e for e in live if e["event"] == "ALS_TRIGGER")
    lora0 = next(e for e in live if e["event"] == "LORA_FIRST_TRIGGER_TX")
    marks = [json.loads(l) for l in open(d / "events.jsonl") if l.strip()]
    gedung = next(m["elapsed_s"] for m in marks if run["kunci"] in m["note"].lower()
                  and not m["note"].lower().startswith("start"))
    hb = [json.loads(l) for l in open(d / "heartbeat_events.jsonl") if l.strip()]
    # LOST acuan = LOST pertama yang heartbeat terakhirnya sesudah mark skenario
    ref = next((e["last_heartbeat_elapsed_s"], e["elapsed_s"]) for e in hb
               if e["event"] == "HEARTBEAT_LOST" and e["last_heartbeat_elapsed_s"] >= gedung)
    t_end = ref[1] + potong
    lost, cur = [], None
    for e in hb:
        if e["event"] == "HEARTBEAT_LOST":
            cur = e["last_heartbeat_elapsed_s"]
        elif e["event"] == "HEARTBEAT_RECOVERED" and cur is not None:
            lost.append((cur, min(e["elapsed_s"], t_end)))
            cur = None
    if cur is not None:
        lost.append((cur, t_end))
    lost = [(a, b) for a, b in lost if a < t_end]
    rows = [r for r in csv.DictReader(open(d / "samples.csv"))
            if r["valid_radio"] in ("1", "True", "true")
            and armed["connected_elapsed_s"] <= float(r["elapsed_s"]) <= t_end]
    kw, _ = load_locked_config(PARAM_FILE, "C-AND", "sik433-v2")
    ev, cause, t_rep = AlsEvaluator(**kw), None, None
    for r in rows:
        ti = float(r["elapsed_s"])
        x = ev.evaluate({p: float(r[p]) for p in PARAMETERS}, armed=ti >= armed["base_elapsed_s"])
        if x.first_trigger and t_rep is None:
            t_rep, cause = ti, trigger_cause(x, "AND")
    assert abs(t_rep - trig["logical_elapsed_s"]) < 0.01, (run["trial"], t_rep, trig["logical_elapsed_s"])
    t = [float(r["elapsed_s"]) for r in rows]
    val = {k: [float(r[k]) for r in rows] for k, _ in IND}
    thr = {}
    for k, _ in IND:
        e = EwmaJacobson(PARAM["alpha"], PARAM["beta"], PARAM["u"])
        thr[k] = [e.update(v).threshold for v in val[k]]
    tx = [r for r in csv.DictReader(open(d / "lora_tx.csv"))
          if r["flags"] == "2" and float(r["tx_start_elapsed_s"]) <= t_end]
    return {"d": d, "armed": armed, "trig": trig, "lora0": lora0, "rows": rows, "t": t, "val": val, "thr": thr,
            "t_conn": armed["connected_elapsed_s"], "t_base": armed["base_elapsed_s"],
            "t_move": armed["move_elapsed_s"], "t_ged": gedung, "t_trig": trig["logical_elapsed_s"],
            "t_lora": lora0["tx_start_elapsed_s"], "lost": lost, "hb": ref, "tx": tx, "t_end": t_end,
            "cause": cause}


def vlines(ax, D, labels=False):
    for a, b in D["lost"]:
        ax.axvspan(a, b, color=C_LOST, alpha=0.22, lw=0, zorder=0)
    ax.axvspan(D["t_conn"], D["t_base"], color=C_WU, alpha=0.10, lw=0, zorder=0)
    ax.axvline(D["t_move"], color=C_SEC, lw=1.0, ls=(0, (1, 2)), zorder=4)
    ax.axvline(D["t_ged"], color=C_GED, lw=1.3, ls=LS_GED, zorder=4)
    ax.axvline(D["t_trig"], color=C_TRIG, lw=1.4, zorder=5)
    ax.axvline(D["t_lora"], color=P.LORA_AKTIF_01, lw=1.4, ls=(0, (1, 1.5)), zorder=5)
    if D["hb"]:
        ax.axvline(D["hb"][0], color=C_RED, lw=1.2, ls=(0, (2, 1.5)), zorder=5)


def gambar01(run, D, out):
    t, val, thr = D["t"], D["val"], D["thr"]
    fig, axes = plt.subplots(4, 1, figsize=(10, 11), sharex=True)
    i0 = next(i for i, ti in enumerate(t) if ti >= D["t_base"])
    for ax, (k, lab) in zip(axes, IND):
        vlines(ax, D)
        ax.plot(t, val[k], color=C_SIG, lw=0.9, zorder=3)
        ax.plot(t[i0:], thr[k][i0:], color=C_EWMA, lw=0.8, zorder=2)
        ax.axhline(HF[k], color=C_TXT, lw=1.2, ls=(0, (5, 3)), zorder=4)
        ax.set_xlim(0, D["t_end"])
        lo = min(min(val[k]), HF[k]) - 15
        ax.set_ylim(lo, max(val[k]) + 15)
        ax.text(2, HF[k], f"Batas Ambang {koma(HF[k])}", fontsize=8, va="bottom", color=C_TXT, bbox=BOX, zorder=6)
        ax.set_ylabel(f"{lab} (raw)", color=C_TXT)
        style(ax)
    # label kejadian di panel RSSI, ditumpuk vertikal agar tidak bertindih
    ax = axes[0]
    y0, y1 = ax.get_ylim()
    ev = [(D["t_move"], f"{run['mulai']} {koma(D['t_move'])} s", C_SEC),
          (D["t_ged"], f"{run['mark']} {koma(D['t_ged'])} s", C_GED),
          (D["t_trig"], f"trigger C-AND {koma(D['t_trig'], 2)} s ({D['cause']['penyebab']})", C_TRIG)]
    if D["hb"]:
        ev.append((D["hb"][0], f"heartbeat terakhir {koma(D['hb'][0], 2)} s\n(LOST {koma(D['hb'][1], 2)} s)",
                   C_RED))
    if abs(D["t_ged"] - D["t_move"]) < 0.5:  # mark skenario = mark mulai jalan (trial 209): satu label saja
        ev.pop(0)
    for j, (x, txt, c) in enumerate(ev):
        ax.text(x + 1.5, y1 - (y1 - y0) * (0.03 + 0.13 * j), txt, color=c, fontsize=8, va="top", bbox=BOX, zorder=8)
    axes[-1].set_xlabel("Waktu sejak recorder mulai (s)", color=C_TXT)
    leg = [Line2D([], [], color=C_SIG, lw=1.2, label="Nilai indikator SiK"),
           Line2D([], [], color=C_TXT, lw=1.2, ls=(0, (5, 3)), label="Batas Ambang (HF-OPS-002)"),
           Line2D([], [], color=C_EWMA, lw=1.0, label="Batas EWMA (estimasi − 4 × deviasi)"),
           Line2D([], [], color=C_SEC, lw=1.0, ls=(0, (1, 2)), label="Mark mulai bergerak"),
           Line2D([], [], color=C_GED, lw=1.3, ls=LS_GED, label="Mark skenario (lift turun / terhalang gedung)"),
           Line2D([], [], color=C_TRIG, lw=1.4, label="Trigger ALS C-AND (live)"),
           Line2D([], [], color=P.LORA_AKTIF_01, lw=1.4, ls=(0, (1, 1.5)), label="LoRa mulai memancar"),
           Line2D([], [], color=C_RED, lw=1.2, ls=(0, (2, 1.5)), label="Heartbeat terakhir sebelum LOST"),
           Patch(color=C_WU, alpha=0.3, label="Warm-up EWMA"),
           Patch(color=C_LOST, alpha=0.4, label="Pi LOST (heartbeat hilang)")]
    fig.legend(handles=leg, loc="upper center", ncol=3, fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.995))
    fig.suptitle(f"{run['skenario']} — trial {run['trial']} ({run['tanggal']}), trigger oleh {run['jenis']}",
                 y=1.02, fontsize=11, color=C_TXT)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(out / f"01_trial{run['trial']}_empat_indikator.png", dpi=200, bbox_inches="tight",
                facecolor="white")
    plt.close(fig)


def gambar02(run, D, out):
    t, val, thr = D["t"], D["val"], D["thr"]
    lim = (min(D["t_ged"], D["t_trig"]) - 20, max(D["t_trig"], D["hb"][1] if D["hb"] else D["t_trig"]) + 10)
    fig, axes = plt.subplots(4, 1, figsize=(10, 9), sharex=True)
    i = min(range(len(t)), key=lambda j: abs(t[j] - D["t_trig"]))
    for ax, (k, lab) in zip(axes, IND):
        vlines(ax, D)
        ax.plot(t, val[k], color=C_SIG, lw=1.0, marker=".", ms=3, zorder=3)
        ax.plot(t, thr[k], color=C_EWMA, lw=0.9, zorder=2)
        ax.axhline(HF[k], color=C_TXT, lw=1.2, ls=(0, (5, 3)), zorder=4)
        ax.set_xlim(*lim)
        vis = [val[k][j] for j in range(len(t)) if lim[0] <= t[j] <= lim[1]]
        vth = [thr[k][j] for j in range(len(t)) if lim[0] <= t[j] <= lim[1]]
        lo = min(min(vis), HF[k], max(min(vth), min(vis) - 40)) - 8
        ax.set_ylim(lo, max(max(vis), max(vth)) + 12)
        c = D["cause"]["indikator"][k]
        ax.plot([t[i]], [val[k][i]], "o", ms=7, color=C_TRIG, mec="white", mew=1.5, zorder=7)
        rel = "<" if c["value"] < c["ewma_threshold"] else "≥"
        hf = "≤" if c["hf_bad"] else ">"
        ax.annotate(f"{c['value']:.0f} {rel} batas EWMA {koma(c['ewma_threshold'])}; {hf} batas ambang {koma(c['floor'])}"
                    f"  → BAD oleh {c['bad_oleh'].replace('HF', 'batas ambang')}", (t[i], val[k][i]),
                    xytext=(10, 6) if t[i] < (lim[0] + lim[1]) / 2 else (-10, 10), textcoords="offset points",
                    ha="left" if t[i] < (lim[0] + lim[1]) / 2 else "right", fontsize=8, color=C_TXT, bbox=BOX,
                    zorder=9)
        ax.text(lim[0] + 0.5, HF[k], f"Batas Ambang {koma(HF[k])}", fontsize=7.5, va="bottom", color=C_TXT, bbox=BOX)
        ax.set_ylabel(f"{lab} (raw)", color=C_TXT)
        style(ax)
    ax = axes[0]
    y0, y1 = ax.get_ylim()
    ev = [(D["t_ged"], f"{run['mark']} {koma(D['t_ged'])} s", C_GED),
          (D["t_trig"], f"trigger {koma(D['t_trig'], 2)} s (+{koma(D['t_trig'] - D['t_ged'])} s dari mark)",
           C_TRIG)]
    if D["hb"]:
        ev.append((D["hb"][0], f"heartbeat terakhir {koma(D['hb'][0], 2)} s", C_RED))
    for j, (x, txt, c) in enumerate(ev):
        if lim[0] <= x <= lim[1]:
            a = axes[1] if j == 2 else ax  # label heartbeat di panel 2 agar tidak menimpa anotasi RSSI
            b0, b1 = a.get_ylim()
            a.text(x + 0.3, b1 - (b1 - b0) * (0.02 + 0.14 * (0 if j == 2 else j)), txt, color=c, fontsize=8,
                   va="top", bbox=BOX, zorder=8)
    axes[-1].set_xlabel("Waktu sejak recorder mulai (s)", color=C_TXT)
    leg = [Line2D([], [], color=C_SIG, lw=1.2, marker=".", label="Nilai indikator SiK"),
           Line2D([], [], color=C_TXT, lw=1.2, ls=(0, (5, 3)), label="Batas Ambang (HF-OPS-002)"),
           Line2D([], [], color=C_EWMA, lw=1.0, label="Batas EWMA"),
           Line2D([], [], color=C_GED, lw=1.3, ls=LS_GED, label="Mark skenario (lift turun / terhalang gedung)"),
           Line2D([], [], color=C_TRIG, lw=1.4, label="Trigger ALS C-AND"),
           Patch(color=C_LOST, alpha=0.4, label="Pi LOST")]
    fig.legend(handles=leg, loc="upper center", ncol=3, fontsize=8, frameon=False, bbox_to_anchor=(0.5, 0.995))
    jud = ("keempat indikator di atas Batas Ambang, turun di bawah batas EWMA" if D["cause"]["penyebab"] == "EWMA"
           else "keempat indikator ≤ Batas Ambang, batas EWMA sudah runtuh (tidak BAD)")
    fig.suptitle(f"Trial {run['trial']} — detail trigger: {jud}", y=1.02, fontsize=11, color=C_TXT)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(out / f"02_trial{run['trial']}_detail_trigger.png", dpi=200, bbox_inches="tight",
                facecolor="white")
    plt.close(fig)


def replay9(D):
    hasil = {}
    for c in CFG:
        kw, _ = load_locked_config(PARAM_FILE, c, "sik433-v2")
        ev, tt = AlsEvaluator(**kw), None
        for r in D["rows"]:
            ti = float(r["elapsed_s"])
            x = ev.evaluate({p: float(r[p]) for p in PARAMETERS}, armed=ti >= D["t_base"])
            if x.first_trigger and tt is None:
                tt = ti
        hb, lost = D["hb"]
        kat = ("MISS" if tt is None else "FP_NORMAL (0 m)" if tt < D["t_move"]
               else "sebelum mark" if tt < D["t_ged"]
               else "sesudah mark" if hb is None
               else f"sesudah mark, {koma(hb - tt)} s sebelum heartbeat terakhir" if tt <= hb
               else f"{koma(tt - hb)} s sesudah heartbeat terakhir" if tt < lost else "sesudah LOST")
        hasil[c] = {"trigger_s": tt, "kategori": kat, "lead_ke_lost_s": None if tt is None else lost - tt}
    return hasil


def statistik_rm1(D):
    """Karakteristik penurunan per indikator: median dasar (base..move), nilai saat trigger dan saat
    heartbeat terakhir, serta laju turun dari mark ke heartbeat terakhir."""
    t, hb = D["t"], D["hb"][0]
    i_tr = min(range(len(t)), key=lambda j: abs(t[j] - D["t_trig"]))
    i_hb = max(j for j in range(len(t)) if t[j] <= hb)
    out = {}
    for k, _ in IND:
        v = D["val"][k]
        dasar = sorted(v[j] for j in range(len(t)) if D["t_base"] <= t[j] < D["t_move"])
        med = dasar[len(dasar) // 2] if len(dasar) % 2 else (dasar[len(dasar) // 2 - 1] + dasar[len(dasar) // 2]) / 2
        out[k] = {"median_dasar": med, "saat_trigger": v[i_tr], "saat_hb_terakhir": v[i_hb],
                  "turun_total": med - v[i_hb], "laju_per_s": (med - v[i_hb]) / (hb - D["t_ged"])}
    return {"durasi_mark_ke_hb_terakhir_s": hb - D["t_ged"], "durasi_mark_ke_lost_s": D["hb"][1] - D["t_ged"],
            "trigger_ke_lost_s": D["hb"][1] - D["t_trig"], "indikator": out}


def gambar05(run, D, out, hasil):
    fig, ax = plt.subplots(figsize=(10, 5.6))
    ax.axvspan(D["t_conn"], D["t_base"], color=C_WU, alpha=0.12, lw=0)
    for a, b in D["lost"]:
        ax.axvspan(a, b, color=C_LOST, alpha=0.22, lw=0)
    for x, c, ls in [(D["t_move"], C_SEC, (0, (1, 2))), (D["t_ged"], C_GED, (0, (4, 2)))]:
        ax.axvline(x, color=c, lw=1.2, ls=ls)
    if D["hb"]:
        ax.axvline(D["hb"][1], color=C_RED, lw=1.2)
    xmax = D["t_end"]
    lab = [(D["t_move"], f"{run['mulai']} {koma(D['t_move'])} s", C_SEC),
           (D["t_ged"], f"{run['mark']} {koma(D['t_ged'])} s", C_GED)]
    if D["hb"]:
        lab.append((D["hb"][1], f"LOST pertama {koma(D['hb'][1])} s", C_RED))
    for j, (x, txt, c) in enumerate(lab):
        ax.text(x + 1, -1.0 - 0.4 * j, txt, color=c, fontsize=8, va="center", bbox=BOX, zorder=6)
    for i, c in enumerate(reversed(CFG)):
        h = hasil[c]
        ax.axhline(i, color=C_GRID, lw=0.6, zorder=0)
        if h["trigger_s"] is None:
            ax.text(D["t_ged"] + 2, i, "tidak terpicu", fontsize=8, color=C_SEC, va="center", bbox=BOX, zorder=6)
            continue
        if h["trigger_s"] > xmax:
            ax.text(xmax * 0.99, i, f"terpicu sesudah LOST ({koma(h['trigger_s'])} s) →", fontsize=8, color=C_RED,
                    va="center", ha="right", bbox=BOX, zorder=6)
            continue
        fp = h["kategori"].startswith("FP")
        col = C_RED if fp or h["kategori"] == "sesudah LOST" else P.HYP if "sesudah heartbeat" in h["kategori"] else P.OK
        ax.plot(h["trigger_s"], i, marker="X" if fp else "o", ms=9, color=col, mec="white", mew=1.2, zorder=5)
        ax.text(h["trigger_s"] + 1.5, i + 0.15, f"{koma(h['trigger_s'])} s · {h['kategori']}", fontsize=8,
                color=C_TXT, va="bottom")
    ax.set_yticks(range(len(CFG)))
    ax.set_yticklabels(list(reversed(CFG)), fontsize=9, color=C_TXT)
    for lbl in ax.get_yticklabels():
        if lbl.get_text() in ("C-AND", "B-AND"):
            lbl.set_fontweight("bold")
    ax.set_ylim(-2.0, 8.7)
    ax.set_xlim(0, xmax * 1.12)
    ax.set_xlabel("Waktu sejak recorder mulai (s)", color=C_TXT)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors=C_SEC, labelsize=8)
    ax.xaxis.set_major_formatter(FuncFormatter(fmt_id))
    leg = [Line2D([], [], marker="o", ls="", ms=8, color=P.OK, label="Trigger sebelum heartbeat terakhir"),
           Line2D([], [], marker="o", ls="", ms=8, color=P.HYP, label="Antara heartbeat terakhir dan LOST"),
           Line2D([], [], marker="X", ls="", ms=9, color=C_RED, label="FP_NORMAL di 0 m"),
           Line2D([], [], marker="o", ls="", ms=8, color=C_RED, label="Trigger sesudah LOST"),
           Patch(color=C_WU, alpha=0.3, label="Warm-up EWMA"), Patch(color=C_LOST, alpha=0.4, label="Pi LOST")]
    fig.legend(handles=leg, loc="upper center", ncol=3, fontsize=8, frameon=False, bbox_to_anchor=(0.5, 1.0))
    fig.suptitle(f"Trial {run['trial']} — trigger pertama sembilan konfigurasi (replay offline, parameter terkunci)",
                 y=1.04, fontsize=11, color=C_TXT)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.savefig(out / "05_sembilan_konfigurasi_linimasa.png", dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def gambar08(run, D, out):
    rxf = ROOT / run["rx"]
    got = {}
    for r in csv.DictReader(open(rxf)):
        if r["kind"] != "RX":
            continue
        f = r["raw"].split(",")
        if f[3] == "OK" and f[4] == str(run["trial"]):
            got[f[5]] = (float(f[13]), float(f[14]))
    tx = [(float(r["tx_start_elapsed_s"]), r["seq"]) for r in D["tx"]]
    lt = [ts for ts, s in tx if s in got]
    lr = [got[s][0] for ts, s in tx if s in got]

    def norm(v):
        lo, hi = min(v), max(v)
        return [(x - lo) / (hi - lo) if hi > lo else 0.5 for x in v]

    t, val = D["t"], D["val"]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 7), sharex=True, gridspec_kw={"height_ratios": [2.2, 1]})
    for ax in (a1, a2):
        vlines(ax, D)
    a1.plot(t, norm(val["rssi"]), color=C_SIG, lw=0.9, label=f"SiK RSSI (raw {min(val['rssi']):.0f}–"
            f"{max(val['rssi']):.0f})")
    a1.plot(t, norm(val["remrssi"]), color=P.SIK_REMRSSI, lw=1.0,
            label=f"SiK REMRSSI (raw {min(val['remrssi']):.0f}–{max(val['remrssi']):.0f})")
    a1.scatter(lt, norm(lr), s=6, color=P.LORA_PT, lw=0, zorder=4)
    a1.plot(lt, norm(lr), color=C_LORA, lw=2.2, zorder=6,
            label=f"LoRa RSSI paket di darat ({koma(min(lr), 0)} s.d. {koma(max(lr), 0)} dBm)")
    a1.set_ylabel("Kekuatan sinyal ternormalisasi (0–1)", color=C_TXT)
    a1.set_ylim(-0.05, 1.25)
    a1.legend(loc="upper right", fontsize=8, frameon=False)
    # PDR per jendela 10 s dari paket trigger (flags 2), waktu = waktu kirim Pi
    t0 = tx[0][0]
    bins = {}
    for ts, s in tx:
        b = int((ts - t0) // 10)
        n, k = bins.get(b, (0, 0))
        bins[b] = (n + 1, k + (s in got))
    xs = [t0 + 10 * b + 5 for b in sorted(bins)]
    ys = [100 * bins[b][1] / bins[b][0] for b in sorted(bins)]
    xe = [x - 5 for x in xs] + [min(xs[-1] + 5, tx[-1][0] + 1)]  # tepi jendela, mulai tepat di LoRa aktif
    ye = ys + [ys[-1]]
    a2.fill_between(xe, ye, 0, color=C_LORA, alpha=0.15, lw=0, step="post")
    a2.step(xe, ye, where="post", color=C_LORA, lw=2.0)
    for x, y in zip(xs, ys):
        if y < 100:
            a2.text(x, y + 2, f"{y:.0f}%", ha="center", fontsize=7.5, color=C_TXT)
    tot = sum(k for _, k in bins.values()), sum(n for n, _ in bins.values())
    a2.set_ylim(0, 115)
    a2.set_ylabel("PDR LoRa per 10 s (%)", color=C_TXT)
    a2.set_xlabel("Waktu sejak recorder mulai (s) — titik LoRa diletakkan pada waktu kirim Pi", color=C_TXT)
    a2.text(0.01, 0.92, f"Total paket trigger diterima {tot[0]}/{tot[1]}", transform=a2.transAxes, fontsize=8,
            color=C_TXT, va="top", bbox=BOX)
    for ax in (a1, a2):
        style(ax)
        ax.set_xlim(0, D["t_end"])
    y0, y1 = a1.get_ylim()
    a1.text(D["t_trig"] + 1, 1.2, f"LoRa aktif {koma(D['t_lora'], 2)} s", color=C_TRIG, fontsize=8, va="top", bbox=BOX)
    a1.text(D["t_ged"] - 1, 1.2, run["mark"], color=C_GED, fontsize=8, va="top", ha="right", bbox=BOX)
    fig.suptitle(f"Trial {run['trial']} — LoRa vs SiK (normalisasi per sinyal, bukan konversi dBm) dan PDR LoRa",
                 y=1.0, fontsize=11, color=C_TXT)
    fig.tight_layout()
    fig.savefig(out / f"08_trial{run['trial']}_sik_vs_lora.png", dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return tot


plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})
ringkas = {}
for run in RUNS:
    out = OUTROOT / f"trial_{run['trial']}"
    out.mkdir(exist_ok=True)
    D = load(run)
    D10 = load(run, POTONG_REPLAY_S)
    gambar01(run, D, out)
    gambar02(run, D, out)
    h = replay9(D10)
    gambar05(run, D, out, h)
    pdr = gambar08(run, D, out) if run["rx"] else None
    ringkas[run["trial"]] = {"sesi": run["sesi"], "penyebab": D["cause"]["penyebab"], "t_move": D["t_move"],
                             "t_mark": D["t_ged"], "t_potong": D["t_end"], "skenario": run["skenario"], "t_trigger": D["t_trig"], "hb_terakhir_dan_lost": D["hb"],
                             "pdr_trigger": pdr, "rm1": statistik_rm1(D10), "sembilan_konfigurasi": h}
(OUTROOT / "ringkasan.json").write_text(json.dumps(ringkas, indent=2, ensure_ascii=False) + "\n")
print(json.dumps({k: {c: (x["trigger_s"] and round(x["trigger_s"], 1), x["kategori"])
                      for c, x in v["sembilan_konfigurasi"].items()} for k, v in ringkas.items()}, indent=1))
