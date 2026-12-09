# Protokol uji LoRa fisik — LORA-PROT-001 (A7)

> **Status: DIKUNCI 21 November 2026 (PG-085)** sebelum uji lapangan; pengguna menyetujui
> seluruh usulan K1–K6. Disusun dari rencana PG-074/075 (permintaan dosen), prosedur run
> `sik433-v2` (VAL-PROT-001) dan kode sampai PG-085. Aturan di sini tidak diubah
> berdasarkan hasil uji; perubahan sesudah melihat data harus dicatat sebagai
> penyimpangan protokol di `PROGRES_SKRIPSI.md`.

Jadwal: **Selasa, 24 November 2026, FILKOM**, lintasan maksimum ±300 m (jangkauan
maksimum LoRa tidak terukur; batasan).

## 1. Tiga uji dan pertanyaannya

| Uji | Pertanyaan | Mode LoRa | Jumlah run | Perintah Pi |
|---|---|---|---|---|
| Uji 1 — jangkauan | Apakah LoRa masih diterima di jarak tempat SiK sudah putus? | `beacon`: memancar tiap 1 s sejak awal | 1–2 | `python3 field_test.py uji1` |
| Uji 2 — switching | Apakah ALS C-AND mengaktifkan LoRa **sebelum** SiK putus, dan berapa jeda sampai paket diterima? | `trigger`: diam sampai ALS memicu, lalu tiap 1 s sampai sesi ditutup | 2 | `python3 field_test.py uji2` |
| Uji 3 — data | Apakah data LoRa sampai utuh (PDR, urutan, CRC, isi sama dengan log TX)? | — (diolah dari data Uji 1 dan 2) | — | `lora_sync.py` |

Konfigurasi terkunci yang dipakai (tidak diubah): ALS **C-AND** PARAM-OPS-001
(α 0,125, β 0,10, u 4), Hard Floor HF-OPS-002, `config_id sik433-v2`. LoRa 390 MHz,
SF10, BW 62,5 kHz, CR 4/5, 20 dBm, paket 17 byte (time-on-air ±659,5 ms).

## 2. Ground truth "SiK putus" (PG-075)

**Putus** = selang waktu ketika **keduanya** terjadi bersamaan selama **≥ 10 detik**:
1. Pi: heartbeat GCS LOST (recorder, `heartbeat_events.jsonl`), dan
2. laptop: tlog Mission Planner tidak menerima telemetri UAV.

**Putus pertama** = putus pertama sesudah mark move pertama. Waktu tlog (jam laptop)
dipetakan ke jam Pi dengan `lora_sync.py` (`host_to_pi`). Kedipan LOST < 10 s atau
LOST yang tidak disertai tlog kosong **bukan** putus.

## 3. Perlengkapan (cek H-1)

**UAV (Pi):** Raspberry Pi + Dragino LoRa Shield (wiring PG-077) dengan **antena 390 MHz
terpasang** (jangan memancar tanpa antena), radio SiK UAV + Pixhawk, catu daya penuh,
sambungan sadap TX/GND SiK yang mengunci.

**Darat (laptop GCS):** laptop **dengan charger/powerbank** (eval 2 gagal karena baterai),
radio SiK darat, Mission Planner, Arduino Uno + Dragino Shield (sketch `lora_rx_gnd.ino`
v2 sudah di-upload) + antena 390 MHz + kabel USB, Python + pyserial, berkas
`lora_rx_logger.py`.

**Lain:** HP dengan GPS untuk jarak, meteran/penanda 0 m, catatan/lembar lapangan,
akses SSH ke Pi (terminal 1 recorder, terminal 2 mark).

Pengaturan laptop: sleep dan USB power saving **mati**; tlog MP aktif (bawaan MP: folder
`Documents\Mission Planner\logs`); jam laptop jangan diubah selama uji.

## 4. Uji meja di lokasi (A6, sekali sebelum run pertama, jarak ±1–2 m)

1. Nyalakan Pi; cek `vcgencmd get_throttled` = `0x0`.
2. Probe LoRa: `venv/bin/python field_test/lora_sx127x.py probe` → RegVersion `0x12`.
3. Laptop: colok Uno, tutup Serial Monitor Arduino, jalankan
   `py lora_rx_logger.py --list` lalu `py lora_rx_logger.py --port COMx` → baris `BOOT` muncul.
4. Pi: `venv/bin/python field_test/lora_sx127x.py tx --trial 90 --count 20 --interval 2 --confirm-tx`.
5. Logger menampilkan baris `RX ... OK` berurutan. Hentikan logger (Ctrl+C).
6. Salin CSV laptop ke Pi, jalankan
   `venv/bin/python field_test/lora_sync.py --rx <csv> --tx logs/lora_tx_<...>_trial90.csv`
   → paket 20/20, `payload_mismatch` kosong, residual kecil (beberapa ms).
7. Bila gagal: jangan mulai Uji 1/2; diagnosis dulu (`lora_rx_diag.ino`, PG-079).

## 5. Alur satu run (sama untuk Uji 1 dan Uji 2)

Urutan wajib: **logger laptop → MP → recorder Pi → mark**. Logger harus jalan lebih
dulu karena membuka port me-reset Uno.

### A. Sebelum berangkat dari 0 m
1. Laptop: `py lora_rx_logger.py --port COMx --out rx_<uji>_<jam>.csv`; tunggu `BOOT`.
2. Laptop: sambungkan Mission Planner ke SiK, pastikan telemetri bergerak (tlog terbentuk).
3. Pi terminal 1: `python3 field_test.py uji1` (atau `uji2`). Catat nomor trial yang tampil
   (101, 102, … atau 201, 202, …). Pastikan layar recorder menunjukkan `sik433-v2` dan
   sumber 51:68.
4. Pi terminal 2: `python3 field_test.py mark` → mark 2 di 0 m (baseline).
5. **Tunggu di 0 m minimal 3 menit** sesudah MP stabil (warm-up ALS dihitung sampai
   mark move pertama). Uji 1: logger harus sudah menampilkan paket `RX OK` tiap ±1 s.

### B. Lintasan (skenario sama dengan run evaluasi)
`0 → 200 m → langkah 10 m sampai 300 m → kembali 200 m → 0 m`

- Sebelum meninggalkan titik: **mark 1 (move)**. Tiba dan berhenti: **mark 2 (hold)**
  dengan jarak GPS HP. Hold **60 s** tiap titik. Jalan pelan ±1 m/s.
- Catat persentase MP di note mark (mis. "MP 95%"), bukan sebagai label.
- Saat recorder menunjukkan LOST: **tetap diam 30–60 s** di posisi itu, lalu lanjut.
- Kejadian non-RF (kabel, daya, aplikasi, laptop) → **mark 4** dengan catatan.
- Uji 2: catat jam/jarak saat recorder menampilkan trigger ALS (pengamatan saja).

### C. Penutupan di 0 m
1. Tiba di 0 m, hold 60 s (mark 2).
2. Tutup recorder normal (Ctrl+C terminal 1). **Uji 2:** recorder lalu mengirim 20 paket
   kalibrasi (flag 0x08, ±20 s, K3) — tetap di 0 m dan biarkan logger laptop jalan sampai
   recorder mencetak "Kalibrasi selesai". Pastikan `summary.json` terbentuk.
3. Hentikan logger laptop (Ctrl+C), putuskan MP (tlog tertutup).
4. Salin ke Pi/flashdisk: CSV logger + tlog MP run ini. Catat nama sesi recorder,
   nomor trial, nama CSV logger, dan nama tlog di lembar lapangan.

### D. Kriteria run dibuang (seperti VAL-PROT-001)
Hanya karena **kegagalan prosedur yang terdokumentasi**: catu daya Pi/laptop mati,
recorder tidak ditutup normal, radio SiK restart, MP/logger tidak merekam, Uno reset di
tengah run (baris `BOOT` kedua). **Bukan** karena hasilnya jelek. Run yang dibuang tetap
dicatat dan disebut di naskah; ulangi bila waktu memungkinkan.

## 6. Urutan hari uji (perkiraan ±40 menit per run)

1. Uji meja (bagian 4) — ±20 menit.
2. **Uji 2 run 1**, lalu **Uji 2 run 2** (prioritas: inti pertanyaan switching).
3. **Uji 1 run 1** (dan run 2 bila waktu cukup).

Alasan Uji 2 didahulukan: lihat K4 (Uji 1 memancar LoRa sepanjang run).

## 7. Analisis sesudah uji (di Pi)

1. Sinkron jam per run:
   `venv/bin/python field_test/lora_sync.py --rx <csv laptop> --tx field_test/data/<sesi>/lora_tx.csv --out-dir field_test/results/sync_<sesi>`
2. Ground truth putus: gabungkan LOST Pi + selang tlog tanpa telemetri (jam tlog → jam Pi),
   ambil putus pertama ≥10 s sesudah move:
   `venv/bin/python field_test/sik_cutoff.py --session field_test/data/<sesi> --tlog <tlog run> --sync field_test/results/sync_<sesi>/sync_summary.json --out-dir field_test/results/cutoff_<sesi>`
   *(skrip dibuat PG-088 sesudah protokol dikunci; hanya menerapkan aturan §2, tidak mengubahnya)*
3. **Uji 1:** per titik hold — PDR LoRa, RSSI/SNR paket LoRa, status SiK (normal/LOST).
   Kesimpulan: di titik mana SiK putus tetapi LoRa masih diterima.
4. **Uji 2:** dari `als_live.jsonl` + `lora_tx.csv` + hasil sinkron:
   - t_decision (keputusan ALS), t_tx paket trigger pertama, t_rx paket trigger pertama
     yang diterima (jam Pi);
   - **switching latency = t_rx − t_decision**;
   - kategori terhadap putus pertama: **berhasil** bila LoRa aktif sebelum putus (makin
     dekat makin baik, lead time = t_putus − t_aktif), **gagal** bila sesudah putus atau
     tidak terpicu (arahan dosen PG-065).
5. **Uji 3:** dari Uji 1 dan 2 — PDR keseluruhan dan per jarak, seq hilang/duplikat,
   paket RXERR/BADCRC, kecocokan isi byte-per-byte dengan log TX.

## 8. Keputusan terkunci (disetujui pengguna 21 November 2026)

| ID | Pertanyaan | Keputusan |
|---|---|---|
| K1 | "LoRa aktif" diukur dari waktu apa? | t_tx paket trigger pertama (Pi); t_rx dilaporkan terpisah sebagai switching latency |
| K2 | Bila paket trigger pertama tidak diterima, latency dihitung dari paket pertama yang diterima? | Ya, dan jumlah paket yang terlewat dilaporkan |
| K3 | Kalibrasi jam akhir di 0 m untuk Uji 2 (agar sinkron tetap ada bila ALS tidak memicu) | Ya: 20 paket flag `FLAG_CAL` 0x08 saat recorder ditutup di 0 m (`--lora-cal`, bawaan 20 untuk `uji2`, 0 untuk `uji1`). Paket kalibrasi dipakai untuk sinkron jam, **tidak** dihitung dalam PDR/latency/Uji 3 |
| K4 | Uji 1 memancar LoRa 20 dBm sepanjang run di dekat SiK 433 MHz — mungkin memengaruhi SiK | Hasil ALS dari Uji 1 tidak dipakai untuk menilai switching; hanya Uji 2 |
| K5 | Jumlah run final | Uji 2: 2 run; Uji 1: 1 run minimum, 2 bila waktu cukup |
| K6 | Hold dan langkah | Sama dengan run evaluasi (hold 60 s, langkah 10 m 200→300 m) |
