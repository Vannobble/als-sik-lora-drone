# Data pengujian

| Folder | Pengujian | Sesi |
|---|---|---|
| [1_percobaan](1_percobaan/) | Percobaan 1–3 (16 November 2026) | 3 |
| [2_evaluasi](2_evaluasi/) | Eval 1–2 (17–18 November 2026) | 2 |
| [3_uji_lora_dan_jarak](3_uji_lora_dan_jarak/) | Uji LoRa dan jarak (24–25 November 2026) | 3 |
| [4_gedung](4_gedung/) | Uji gedung (28–29 November 2026) | 26 |
| [5_lift](5_lift/) | Uji turun lift (29 November 2026) | 7 |
| [6_dibuang](6_dibuang/) | Sesi yang dibuang, tidak dipakai dalam hasil | 5 |
| [7_desember_tambahan](7_desember_tambahan/) | Rekaman tambahan sesudah pengujian utama, tidak dipakai di laporan | 12 |

Nama folder diakhiri ID sesi asli (tanggal, jam, mikrodetik). Isi rekaman tidak diubah.

## Letak data RADIO_STATUS

| Berkas di tiap folder sesi | Isi |
|---|---|
| `samples.csv` | RADIO_STATUS yang sudah diuraikan, satu baris per sampel. **Mulai dari sini** |
| `mavlink.jsonl` | Pesan MAVLink yang terbaca, termasuk RADIO_STATUS dan heartbeat |
| `serial.bin` | Byte mentah dari jalur serial radio |

| Kolom `samples.csv` | Arti |
|---|---|
| `elapsed_s` | Detik sejak rekaman dimulai |
| `rssi`, `noise` | Kekuatan sinyal dan derau di radio UAV (nilai raw SiK, bukan dBm) |
| `remrssi`, `remnoise` | Kekuatan sinyal dan derau di radio darat, dilaporkan balik ke UAV |
| `snr_local`, `snr_remote` | `rssi - noise` dan `remrssi - remnoise` |

Jalur lama `field_test/data/<ID sesi>`, yang disebut di laporan dan dipakai skrip analisis, tetap ada sebagai pintasan (symlink) ke folder ini. Di situs GitHub, buka datanya dari tabel di atas. Di Windows, symlink perlu diaktifkan di Git (`core.symlinks=true`).
