# HF eksploratif sik433-v2 — 3 run pengembangan (PG-031, 16 Nov 2026)

Metode = aturan HF-OPS-001: P95 (interpolasi linear) sampel RF valid pada
[heartbeat terakhir − 10 s, heartbeat terakhir] sebelum episode LOST; gabungan = P95
sampel kumpulan. Dua varian: episode LOST terpanjang (aturan lama) dan LOST pertama.
Satuan raw / selisih raw. Eksploratif, bukan HF v2 final.

| Run | Sesi | Varian | Ep | n | REM=0 | RSSI | REMRSSI | SNR lokal | REMSNR |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 20261116_193158_003208 | terpanjang | 12 | 9 | 0 | 73,6 | 62,6 | 17,6 | 6,0 |
| 2 | 20261116_203018_895149 | terpanjang | 22 | 8 | 5 | 71,0 | 60,0 | 9,65 | 29,0 |
| 3 | 20261116_211914_807600 | terpanjang | 17 | 9 | 6 | 63,6 | 51,0 | 14,0 | 17,0 |
| Gab. | — | terpanjang | — | 26 | 11 | 73,0 | 62,0 | 16,75 | 29,0 |
| 1 | | LOST pertama | 1 | 8 | 0 | 80,6 | 74,0 | 21,95 | 20,0 |
| 2 | | LOST pertama | 1 | 7 | 0 | 76,0 | 62,0 | 16,7 | 26,0 |
| 3 | | LOST pertama | 1 | 10 | 0 | 77,0 | 65,0 | 19,0 | 31,65 |
| Gab. | — | LOST pertama | — | 25 | 0 | 77,8 | 73,4 | 19,8 | 30,0 |

Catatan: jendela episode terpanjang ketiga run langsung menyusul pemulihan episode
sebelumnya (11, 21, 16) sehingga bersinggungan gap heartbeat; run 2 & 3 memuat REMRSSI 0.
Jendela LOST pertama bersih (tanpa REMRSSI 0, tanpa outage sebelumnya).
Skrip: hf3.py (floor), hf3b.py (median hold run 3), ovl.py (overlap pra-LOST).
