# Jawaban rumusan masalah — set final Bab 6 (PG-119/120, 1 Des 2026)

Sumber angka: `ringkasan.json` (skrip `buat_grafik.py`, replay dengan PARAM-OPS-001 dan HF-OPS-002 terkunci),
`field_test/hard_floor_operasional_v2.json`, `field_test/parameter_als_v2.json`,
`field_test/results/sweep_ofat_v2_dev_v1/`, `field_test/results/validation_v2_final/REPORT.md`.
Acuan putus = Pi menyatakan LOST (heartbeat hilang 5 s, sesuai failsafe ArduPilot). Data sesudah
LOST + 10 s (recovery) tidak dipakai.

| Trial | Tanggal | Skenario | Penyebab trigger live |
|---|---|---|---|
| 242 | Min 29 Nov | Turun lift lantai 9 → 1 (±38 m), UAV dipegang | EWMA |
| 236 | Min 29 Nov | Turun lift lantai 9 → 1 | EWMA |
| 231 | Sab 28 Nov | Jalan kaki di luar, terhalang gedung | Hard Floor |
| 227 | Sab 28 Nov | Jalan kaki di luar, terhalang gedung | Hard Floor |
| 209 | Rab 25 Nov | Jalan kaki menjauh tanpa halangan (UJT-001) | Hard Floor |

## RM1 — karakteristik penurunan sinyal menjelang putus

Median dasar = median sampel dari akhir warm-up sampai mark mulai bergerak. Laju = (median dasar − nilai
saat heartbeat terakhir) / (heartbeat terakhir − mark skenario), satuan raw/s.

| Trial | Mark → heartbeat terakhir (s) | RSSI dasar → hb terakhir (laju) | REMRSSI | SNR lokal | SNR remote |
|---|---:|---|---|---|---|
| 242 lift | 25,3 | 201 → 83 (4,66) | 182 → 71 (4,38) | 140 → 56 (3,32) | 131 → 23 (4,27) |
| 236 lift | 9,2 | 201 → 79 (13,23) | 184 → 85 (10,74) | 140 → 21 (12,91) | 134 → 25 (11,82) |
| 231 gedung | 21,0 | 177 → 76 (4,80) | 165 → 59 (5,04) | 113 → 15 (4,66) | 132 → 22 (5,23) |
| 227 gedung | 51,9 | 162 → 45 (2,26) | 149 → 48 (1,95) | 96 → 24 (1,39) | 115 → 16 (1,91) |
| 209 jarak | 284,8 | 185 → 63 (0,43) | 172,5 → 61 (0,39) | 129 → 33 (0,34) | 129,5 → 16 (0,40) |

- Ketiga skenario berakhir di nilai yang serupa (RSSI ±45–83, REMRSSI ±48–85) — sekitar Hard Floor.
- Yang berbeda adalah kecepatannya: jarak tanpa halangan ±0,4 raw/s (bertahap, ±5 menit), terhalang
  gedung ±1,4–5,2 raw/s (21–52 s), turun lift ±3,3–13,2 raw/s (9–25 s, mendadak).
- Pada lift, keempat indikator turun bersamaan sejak lift bergerak; SNR lokal dan RSSI paling cepat.

## RM2 — nilai Hard Floor (HF-OPS-002, dikunci 16 Nov 2026)

RSSI **77,8** · REMRSSI **73,4** · SNR lokal **19,8** · SNR remote **30,0** (raw). Metode: P95 gabungan
(interpolasi linear) dari 25 sampel dalam jendela 10 s sebelum heartbeat terakhir episode LOST pertama,
3 run pengembangan 16 Nov (FILKOM, Tx 20 dBm). Dipakai tanpa perubahan pada validasi dan seluruh uji
lapangan sesudahnya. Saat trigger HF, nilai keempat indikator sudah ≤ floor (231: 76/59/15/22;
227: 32/48/10/16; 209: 74/65/17/23).

## RM3 — perbandingan Hard Floor, EWMA, dan gabungan

### Penyesuaian parameter (OFAT, sebelum validasi)
Nilai awal = referensi Jacobson/RFC 6298 (α 0,125; β 0,25; u 4). OFAT pada 3 run pengembangan dengan aturan
yang ditetapkan lebih dulu (wajib 0 false positive di 0 m dan 0 miss). C-AND dengan nilai referensi gagal
syarat: run 1 terpicu di 0 m (90,7 s, FP_NORMAL), run 2–3 jauh lebih awal (DINI). Hanya C-AND β 0,10
(identik α 0,05) yang lolos (DINI/TARGET/DINI, 0 FP, 0 miss); β dipilih agar α tetap referensi.
PARAM-OPS-001 dikunci 16 Nov, sebelum validasi 17–18 Nov dan seluruh uji LoRa 24–29 Nov; tidak diubah lagi.

### Validasi offline (2 run, 17–18 Nov)
B-AND dan C-AND TARGET 2/2; mode A 0/2 (FP_NORMAL/TELAT); A-OR/C-OR FP_NORMAL.

### Uji lapangan dengan LoRa (lead = waktu trigger sebelum Pi LOST)

| Trial | A-AND (EWMA saja, β 0,25) | B-AND (HF saja) | **C-AND (gabungan)** | Latency switching |
|---|---|---|---|---:|
| 242 lift | tidak terpicu | 5,0 s (0,1 s sesudah hb terakhir) | **21,9 s** | 659,0 ms |
| 236 lift | tidak terpicu | sesudah LOST (gagal) | **11,4 s** | 656,9 ms |
| 231 gedung | 97,9 s (2,9 s sesudah mulai jalan, sebelum gedung) | 5,2 s | **5,2 s** | TX gagal |
| 227 gedung | tidak terpicu | 2,8 s | **2,8 s** | 661,3 ms |
| 209 jarak | tidak terpicu | 82,0 s | **82,0 s** | 665,2 ms |

- C-AND aktif sebelum putus 5/5; B-AND 4/5 (236 gagal); A-AND tidak ada trigger bermakna.
- Penurunan mendadak (lift): C-AND 15–17 s lebih awal dari B-AND; pemicu = EWMA (keempat indikator di
  bawah ambang EWMA, masih di atas floor). Penurunan bertahap (gedung, jarak): C-AND = B-AND; pemicu = HF.
- A-AND tidak terpicu di lift karena β 0,25 membuat ambang EWMA ikut runtuh; dengan β 0,10 EWMA saja
  terpicu di waktu yang sama dengan C-AND (69,29 / 103,56 s).
- A-OR dan C-OR terpicu di 0 m pada kelima trial (alarm palsu); AND paling tepat.
- Switching latency SiK → LoRa 656,9–665,2 ms (4 trial; 231 TX LoRa gagal, keputusan ALS tetap sah).

## Batasan yang tetap ditulis
- Acuan putus = Pi LOST; putus versi Pi + tlog hanya tersedia untuk 209 (594,6 s).
- Trial 227 punya LOST pendek 81–96 s sebelum mark gedung.
- UAV dipegang orang, tidak terbang; lift/gedung mewakili kondisi terhalang, bukan pabrik/terowongan nyata.
- Parameter C-AND dipilih dari 3 run pengembangan (OFAT, bukan optimum global).
