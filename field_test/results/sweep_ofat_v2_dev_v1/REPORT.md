# Sweep OFAT sik433-v2 — 3 run pengembangan (PG-033, 16 Nov 2026)

Input: 20261116_193158_003208, 20261116_203018_895149, 20261116_211914_807600.
Floor: HF-OPS-002. Mode A/B/C x OR/AND/MAJORITY x 9 set OFAT = 81 konfigurasi/sesi
(B: 1 set efektif). Tanpa output perangkat.

Warm-up (EVAL-PROT-001): blok dekat awal = sampel RF valid sejak heartbeat CONNECTED
sampai mark `move` pertama; floor(N/2) warm-up, sisanya evaluasi normal.
N = 91/222/129; --baseline-seconds = 52,83 / 118,39 / 72,56 s.

Kategori trigger pertama (usulan agen; label critical belum ditetapkan pengguna):
- FP_NORMAL: di evaluasi normal 0 m (sebelum move pertama).
- DINI: sesudah move, sebelum t0.
- TARGET: [t0, LOST pertama). t0 = mulai hold titik terakhir sebelum titik LOST pertama
  (225 m 758,9 s; 210 m 553,5 s; 200 m 379,2 s).
- TELAT: sesudah LOST pertama. MISS: tidak terpicu.

File: per_config_session.csv, ranking.csv, selected_per_mode_comb.json, aggregate.py,
subfolder per sesi (replay.json, summary.csv, triggers.jsonl).
