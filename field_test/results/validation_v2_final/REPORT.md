# Validasi sik433-v2 — VAL-PROT-001 (PG-043)

Protokol: `field_test/validation_protocol_v2.json` (dikunci 17 Nov 2026 sebelum run evaluasi 3).
Floor HF-OPS-002, parameter PARAM-OPS-001, t0 T0-ANN-001 mekanis, LOST pertama = LOST pertama
sesudah mark move pertama. Rekaman penuh, tanpa jendela. Jalankan ulang: `evaluate.py`
(`--check-dev` mereproduksi t0/LOST/warm-up 3 run pengembangan secara persis).

| Run | Status |
|---|---|
| 20261117_210914_304614 (eval 1) | dipakai |
| 20261117_215339_733781 (eval 2) | dibuang: gagal prosedur (laptop GCS mati, recorder tidak ditutup); arsip di `../validation_v2_eval_v1/` |
| 20261118_201549_025715 (eval 3 run 20:15) | dibuang: gagal perangkat (radio UAV restart di tengah run, data berhenti sejak 2.514 s, Pixhawk perlu power cycle); arsip di `../eval3_analisis_20261118/` |
| 20261118_212420_939770 (eval 3, run 21:24) | dipakai (keputusan pengguna 18 Nov 2026) |

**Validasi final = 2 run: eval 1 + eval 3 (run 21:24).**

Eval 1: warm-up N 191 (baseline 135,506 s); move 257,72; t0 559,57 (200 m); LOST pertama 677,26 s (210 m).

| Konfigurasi | Trigger (s) | Kategori | t − t0 (s) | Lead ke LOST (s) |
|---|---:|---|---:|---:|
| A-OR, C-OR | 160,56 | FP_NORMAL | −399,0 | 516,7 |
| A-AND | 2405,68 | TELAT (saat balik ke 0 m) | 1846,1 | — |
| A-MAJORITY, C-MAJORITY | 409,46 | DINI | −150,1 | 267,8 |
| B-OR | 483,50 | DINI | −76,1 | 193,8 |
| B-MAJORITY | 508,62 | DINI | −50,9 | 168,6 |
| B-AND, C-AND (β 0,10) | 667,76 | TARGET | 108,2 | 9,5 |

Eval 3 (run 21:24): warm-up N 195 (baseline 107,637 s); move 225,33; t0 48,22 (0 m, batasan titik jauh pertama); LOST pertama 319,67 s (200 m, kedip 0,7 s). Rincian sinyal: `../eval_212420_analisis_20261118/REPORT.md`.

| Konfigurasi | Trigger (s) | Kategori | t − t0 (s) | Lead ke LOST (s) |
|---|---:|---|---:|---:|
| A-OR, A-AND, A-MAJORITY, C-OR, C-MAJORITY | 140,64 | FP_NORMAL | 92,4 | 179,0 |
| C-AND (β 0,10) | 237,52 | TARGET | 189,3 | 82,1 |
| B-OR | 275,51 | TARGET | 227,3 | 44,2 |
| B-MAJORITY | 283,57 | TARGET | 235,4 | 36,1 |
| B-AND | 304,79 | TARGET | 256,6 | 14,9 |

## Rekap 2 run
| Konfigurasi | Eval 1 | Eval 3 (21:24) | TARGET |
|---|---|---|---:|
| A-OR | FP_NORMAL | FP_NORMAL | 0/2 |
| A-AND | TELAT | FP_NORMAL | 0/2 |
| A-MAJORITY | DINI | FP_NORMAL | 0/2 |
| B-OR | DINI | TARGET | 1/2 |
| B-AND | TARGET | TARGET | 2/2 |
| B-MAJORITY | DINI | TARGET | 1/2 |
| C-OR | FP_NORMAL | FP_NORMAL | 0/2 |
| C-AND | TARGET | TARGET | 2/2 |
| C-MAJORITY | DINI | FP_NORMAL | 0/2 |

Catatan: t0 eval 3 jatuh di 0 m, sehingga TARGET eval 3 mencakup seluruh perjalanan 0→200 m (lebih longgar daripada eval 1, t0 di 200 m). Dua run bukan bukti statistik.

Hanya replay offline; latency switching/LoRa fisik belum ada.
