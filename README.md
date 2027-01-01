# Sistem Komunikasi Cadangan pada Drone Menggunakan Exponential Weighted Moving Average dan Batas Ambang

Kode dan data uji inti skripsi: **Adaptive Link Steering (ALS)** yang memantau kualitas link
telemetri utama SiK 433 MHz (RSSI, REMRSSI, SNR lokal, SNR remote dari `RADIO_STATUS`) dan
mengaktifkan kanal cadangan LoRa **sebelum** link utama putus.

Deteksi memakai tiga mode, masing-masing dengan voting OR / AND / majority atas empat indikator:

- **A – EWMA** (Jacobson, α 0,125 / β 0,10 / u 4): mendeteksi penurunan mendadak.
- **B – Batas Ambang** (Hard Floor HF-OPS-002): mendeteksi penurunan bertahap.
- **C – Gabungan** A + B. Konfigurasi utama: **C-AND**.

**Catatan β:** nilai referensi Jacobson adalah 0,25. β 0,10 dipilih lewat OFAT pada data
pengembangan dan sudah dikunci untuk C-AND sebelum evaluasi (`parameter_als_v2.json`). Konfigurasi
EWMA lain semula memakai 0,25, lalu disamakan menjadi 0,10 lewat replay sesudah data evaluasi
dibuka (`parameter_als_v3.json`, 13 Desember 2026). Hasil C-AND dan Mode B tidak berubah.

## Struktur

| Lokasi | Isi |
|---|---|
| `src/` | Inti ALS: `ewma.py`, `hard_floor.py`, `decision.py`, `evaluator.py`. Berkas lain di folder ini adalah demo/prototipe awal (lihat bawah) |
| `field_test/` | Recorder MAVLink/SiK, ALS live, replay, driver LoRa SX127x (SPI Pi), logger & sinkron jam LoRa |
| `field_test/lora_rx_gnd/` | Sketsa Arduino Uno + Dragino LoRa Shield (penerima darat) |
| `field_test/*.json` | Parameter terkunci: `hard_floor_operasional_v2.json`, `parameter_als_v2.json`, `parameter_als_v3.json`, `t0_annotation_v2.json`, `validation_protocol_v2.json` |
| `field_test/tests/` | Unit test |
| [`pengujian/`](pengujian/) | **Rekaman mentah (RADIO_STATUS), dipisah per pengujian** |
| `field_test/data/` | Pintasan jalur lama ke `pengujian/`, dipakai skrip dan disebut di laporan |
| `field_test/results/` | Analisis & grafik hasil |
| `logs/` | CSV logger LoRa laptop dan tlog Mission Planner pendukung trial |

## Program yang dipakai saat pengujian

Pengujian dijalankan dengan `field_test.py`, yang membaca data MAVLink asli dari radio SiK lewat
`/dev/serial0` (57.600 baud, `field_test/settings.json`). Alurnya:

`field_test.py` → `field_test/field_test.py` (perintah) → `field_test/record.py` (baca serial dan parsing
`RADIO_STATUS`) → `field_test/als_live.py` (keputusan dan LoRa) → `src/evaluator.py` (EWMA, Batas Ambang, voting).

| Perintah | Mode LoRa | Nomor trial | Kegunaan |
|---|---|---|---|
| `python3 field_test.py uji1` | `beacon`: memancar sejak awal | 101, 102, ... | Uji jangkauan LoRa |
| `python3 field_test.py uji2` | `trigger`: diam sampai ALS memicu | 201, 202, ... | Uji switching; dipakai pada trial 201–242 |

Keduanya diatur oleh `UJI_SHORTCUTS` di `field_test/field_test.py`.

`src/main.py`, `src/config.py`, `src/data_source.py`, dan `src/mavlink_reader.py` adalah demo/prototipe awal untuk
mencoba alur program tanpa perangkat, karena itu `DATA_SOURCE` bernilai `"simulator"`. Berkas tersebut dan nilai di
`src/config.py` **tidak dipakai saat pengambilan data maupun analisis**.

## Data uji yang disertakan

| Folder | Isi |
|---|---|
| [`pengujian/1_percobaan/`](pengujian/1_percobaan/) | Percobaan 1–3 (16 November 2026), 3 sesi |
| [`pengujian/2_evaluasi/`](pengujian/2_evaluasi/) | Eval 1–2 (17–18 November 2026), 2 sesi |
| [`pengujian/3_uji_lora_dan_jarak/`](pengujian/3_uji_lora_dan_jarak/) | Uji LoRa dan jarak (24–25 November 2026), 3 sesi |
| [`pengujian/4_gedung/`](pengujian/4_gedung/) | Uji gedung (28–29 November 2026), 26 sesi |
| [`pengujian/5_lift/`](pengujian/5_lift/) | Uji turun lift (29 November 2026), 7 sesi |
| [`pengujian/6_dibuang/`](pengujian/6_dibuang/) | Sesi yang dibuang menurut Tabel B.1, 5 sesi |
| [`pengujian/7_desember_tambahan/`](pengujian/7_desember_tambahan/) | Rekaman tambahan 16 dan 19 Desember, tidak dipakai di laporan, 12 sesi |

Data RADIO_STATUS ada di `samples.csv` pada tiap folder sesi. Arti kolomnya ada di [`pengujian/README.md`](pengujian/README.md).

Field `site` "Lapangan Pakisaji" pada `metadata.json` adalah nilai bawaan program, bukan lokasi uji.
Data mentah tidak diubah; lokasi pengujian dijelaskan pada laporan.

Rekaman lain (uji pendahuluan konfigurasi v1, uji coba singkat, sesi cek alat bulan Desember, sintetis, naskah) tidak disertakan.

## Hasil utama

- `field_test/results/hf_v2_eksploratif_3run_v1/` — penetapan Batas Ambang
- `field_test/results/sweep_ofat_v2_dev_v1/` — sweep OFAT parameter EWMA
- `field_test/results/validation_v2_final/REPORT.md` — validasi 9 konfigurasi (sebelum penyeragaman β)
- `field_test/results/replay_beta010_20261213/hasil.json` — hasil replay dengan β 0,10 untuk semua konfigurasi EWMA
- `field_test/results/pembanding_semua_konfigurasi_20261229/` — pembanding konfigurasi pada trial 209–242 (Tabel B.4: 27 rekaman, 15 LOST; C-AND aktif sebelum LOST pada 12 dari 15), disusun sesudah pengujian
- `field_test/results/grafik_bab6_20261201/REPORT.md` — jawaban rumusan masalah (set Bab 6)
- `field_test/results/grafik_batas_ambang_20261203/` — grafik final
- `field_test/results/contoh_hitung_20261201/` — contoh perhitungan dari data asli

## Perubahan kode sesudah pengujian

Pada 11 dari 23 rekaman uji skenario 25–29 November yang memicu ALS, modul LoRa bermasalah saat memancar.
Pemulihan otomatis (pemeriksaan mode radio dan durasi pancar, reset, lalu satu kali kirim ulang) ditambahkan
pada 29 Desember 2026 di `lora_sx127x.py`, `als_live.py`, dan `record.py`. Kode ini **dibuat sesudah
pengujian dan tidak dipakai saat pengambilan data**. Deteksi reset dan pemulihannya sudah diperiksa pada
modul tanpa memancar, tetapi belum diuji sambil memancar. Versi sebelum perubahan ada di commit `8e9898c`.

## Menjalankan

```bash
python3 -m venv venv && venv/bin/pip install -r field_test/requirements.txt
venv/bin/python -m unittest discover -s field_test/tests -v
```

Detail CLI recorder/replay/LoRa ada di `field_test/README.md`.
