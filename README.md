# Sistem Komunikasi Cadangan pada Drone Menggunakan Exponential Weighted Moving Average dan Batas Ambang

Kode dan data uji inti skripsi: **Adaptive Link Steering (ALS)** yang memantau kualitas link
telemetri utama SiK 433 MHz (RSSI, REMRSSI, SNR lokal, SNR remote dari `RADIO_STATUS`) dan
mengaktifkan kanal cadangan LoRa **sebelum** link utama putus.

Deteksi memakai tiga mode, masing-masing dengan voting OR / AND / majority atas empat indikator:

- **A – EWMA** (Jacobson, α 0,125 / β 0,25 / u 4): mendeteksi penurunan mendadak.
- **B – Batas Ambang** (Hard Floor HF-OPS-002): mendeteksi penurunan bertahap.
- **C – Gabungan** A + B. Konfigurasi utama: **C-AND** (β 0,10).

## Struktur

| Lokasi | Isi |
|---|---|
| `src/` | Inti ALS: `ewma.py`, `hard_floor.py`, `decision.py`, `evaluator.py` |
| `field_test/` | Recorder MAVLink/SiK, ALS live, replay, driver LoRa SX127x (SPI Pi), logger & sinkron jam LoRa |
| `field_test/lora_rx_gnd/` | Sketsa Arduino Uno + Dragino LoRa Shield (penerima darat) |
| `field_test/*.json` | Parameter terkunci: `hard_floor_operasional_v2.json`, `parameter_als_v2.json`, `t0_annotation_v2.json`, `validation_protocol_v2.json` |
| `field_test/tests/` | Unit test |
| `field_test/data/` | Rekaman mentah trial yang dipakai di laporan (lihat di bawah) |
| `field_test/results/` | Analisis & grafik hasil |
| `logs/` | CSV logger LoRa laptop dan tlog Mission Planner pendukung trial |

## Data uji yang disertakan

| Sesi | Peran |
|---|---|
| `20261116_193158_003208`, `20261116_203018_895149`, `20261116_211914_807600` | 3 run pengembangan (penetapan Batas Ambang, OFAT) |
| `20261117_210914_304614`, `20261118_212420_939770` | 2 run validasi (`results/validation_v2_final`) |
| `20261125_203538_096598` | Uji 2 trial 208: switching SiK→LoRa oleh ALS live |
| `20261125_213638_158716` | Trial 209: jalan menjauh tanpa halangan |
| `20261128_211639_851025`, `20261128_213513_034404` | Trial 227 / 231: terhalang gedung |
| `20261129_212616_583749`, `20261129_214413_474622` | Trial 236 / 242: simulasi turun lift |

Rekaman lain (uji pendahuluan konfigurasi v1, sesi gagal/dibuang, sintetis, naskah) tidak disertakan.

## Hasil utama

- `field_test/results/hf_v2_eksploratif_3run_v1/` — penetapan Batas Ambang
- `field_test/results/sweep_ofat_v2_dev_v1/` — sweep OFAT parameter EWMA
- `field_test/results/validation_v2_final/REPORT.md` — validasi 9 konfigurasi
- `field_test/results/grafik_bab6_20261201/REPORT.md` — jawaban rumusan masalah (set Bab 6)
- `field_test/results/grafik_batas_ambang_20261203/` — grafik final
- `field_test/results/contoh_hitung_20261201/` — contoh perhitungan dari data asli

## Menjalankan

```bash
python3 -m venv venv && venv/bin/pip install -r field_test/requirements.txt
venv/bin/python -m unittest discover -s field_test/tests -v
```

Detail CLI recorder/replay/LoRa ada di `field_test/README.md`.
