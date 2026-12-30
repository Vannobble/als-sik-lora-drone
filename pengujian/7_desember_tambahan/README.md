# Rekaman tambahan (16 dan 19 Desember 2026)

Dua belas trial ini direkam **sesudah pengujian utama dan tidak dipakai dalam hasil laporan**. Semuanya disertakan, termasuk alarm terlalu dini dan sesi dengan gangguan modul LoRa. Trial 259 dan 260 direkam saat pengambilan foto dokumentasi. Rute trial 261–268 tidak tercatat. Konfigurasi: C-AND, `parameter_als_v2.json`.

| Folder | Pemicu | RSSI / REMRSSI / SNR lokal / SNR remote | Trigger terhadap mark mulai bergerak | Paket LoRa terpancar | Keterangan |
|---|---|---|---|---|---|
| [Trial_259_20261216_191550_347394](Trial_259_20261216_191550_347394/) | EWMA | 196 / 177 / 139 / 127 | +4,2 s | 8 dari 59 | Terpicu sesudah bergerak, tanpa LOST sesudahnya |
| [Trial_260_20261216_192341_357186](Trial_260_20261216_192341_357186/) | EWMA | 204 / 182 / 150 / 130 | -8,2 s | 259 dari 632 | **Alarm saat masih diam** |
| [Trial_261_20261219_184556_483783](Trial_261_20261219_184556_483783/) | Batas Ambang | 77 / 66 / 14 / 19 | +187,6 s | 215 dari 215 | LOST sesudah trigger |
| [Trial_262_20261219_185549_748861](Trial_262_20261219_185549_748861/) | Batas Ambang | 70 / 59 / 11 / 7 | +65,7 s | 128 dari 149 | LOST sesudah trigger |
| [Trial_263_20261219_190059_316598](Trial_263_20261219_190059_316598/) | EWMA | 154 / 142 / 103 / 118 | +20,8 s | 294 dari 296 | Link sudah putus-putus sejak awal |
| [Trial_264_20261219_190948_938967](Trial_264_20261219_190948_938967/) | tidak terpicu | – | – | 0 dari 20 | Tanpa mark mulai bergerak, link putus-putus |
| [Trial_265_20261219_191327_117969](Trial_265_20261219_191327_117969/) | EWMA | 157 / 135 / 98 / 105 | -21,3 s | 78 dari 78 | **Alarm saat masih diam**, tanpa LOST |
| [Trial_266_20261219_191711_007951](Trial_266_20261219_191711_007951/) | EWMA | 146 / 133 / 95 / 106 | +14,0 s | 41 dari 41 | Terpicu sesudah bergerak, tanpa LOST |
| [Trial_267_20261219_192159_506221](Trial_267_20261219_192159_506221/) | Batas Ambang | 77 / 55 / 15 / 28 | +125,0 s | 13 dari 124 | LOST sesudah trigger |
| [Trial_268_20261219_192906_602288](Trial_268_20261219_192906_602288/) | EWMA | 170 / 151 / 113 / 121 | +5,2 s | 26 dari 26 | Terpicu sesudah bergerak, tanpa LOST |
| [Trial_269_20261219_193005_815834](Trial_269_20261219_193005_815834/) | Batas Ambang | 69 / 53 / 16 / 30 | +103,7 s | 152 dari 152 | Melewati Gedung F FILKOM UB; LOST sesudah trigger; 151 dari 152 paket LoRa diterima |
| [Trial_270_20261219_193527_392947](Trial_270_20261219_193527_392947/) | Batas Ambang | 71 / 54 / 10 / 30 | +114,5 s | 0 dari 152 | Melewati Gedung F FILKOM UB; tanpa LOST; modul LoRa tidak memancar |

- **Batas Ambang:** keempat indikator sudah pada atau di bawah 77,8 / 73,4 / 19,8 / 30,0.
- **EWMA:** keempat indikator turun di bawah batas adaptif, walaupun nilainya masih di atas Batas Ambang.
- Tanda minus berarti sampel pemicu terjadi saat masih diam; ALS baru aktif ketika mark mulai bergerak masuk.
- Paket dihitung terpancar bila durasi pancarnya sekitar 660 ms. Durasi sekitar 1 ms berarti modul tidak memancar.
- Log penerima trial 269 dan 270 ada di `logs/uji_gedung_20261219/`.

Arti berkas dan kolom: [penjelasan data](../README.md).
