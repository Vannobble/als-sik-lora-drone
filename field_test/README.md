# Paket uji lapangan — karakterisasi Hard Floor SiK 433 MHz

Acuan terbaru: proposal versi Word di `/home/raspi/docs`, khususnya §3.4.
Perangkat: Cube Orange, SiK telemetry **433 MHz**, Raspberry Pi 4B,
serta Dragino LoRa sebagai cadangan (tidak diaktifkan recorder). Akuisisi mengikuti kode yang berhasil
di `../fix_telem_sniff.py`: `serial.Serial`, parser `v20.ardupilotmega`, membaca
byte satu per satu. Perekaman langsung berjalan; heartbeat dipantau tanpa mengirim MAVLink/serial.

## Hasil yang ingin dibawa pulang

1. Data asli radio beserta waktu, jarak, konfigurasi, dan kondisi link teramati.
2. Distribusi RSSI, REMRSSI, SNR lokal, SNR remote per titik dan per hari.
3. Empat **kandidat** Hard Floor, bukti overlap kelas, dan evaluasi hari terpisah.
4. Catatan titik yang belum tercapai atau belum menghasilkan kondisi kritis.

Paket ini menjalankan tahap karakterisasi. Pengukuran latency aktivasi LoRa dan
eksperimen perangkat nyata merupakan tahap lanjutan. Evaluasi EWMA offline/replay
sudah tersedia pada bagian 9. DSRA tidak digunakan.

## 1. Persiapan program

### Cara paling singkat: pengaturan tersimpan

Dari `/home/raspi/skripsi`, cukup jalankan:

```bash
python3 field_test.py
```

Perekaman langsung dimulai menggunakan **`field_test/settings.json`**. Peluncur
otomatis memakai venv proyek yang sudah ada. Pengaturan tersimpan: `/dev/serial0`,
57600 baud, config `sik433-v1`, run 1, operator Hansel. Data selalu disimpan ke
`/home/raspi/skripsi/field_test/data/`, terlepas dari direktori kerja. Tanggal dan
nama folder sesi dibuat otomatis. Hentikan dengan Ctrl+C.

### Pembaruan perekam: heartbeat otomatis

Pengaturan tambahan sudah disimpan: **GCS `255:190`**, tipe GCS 6/autopilot 8,
timeout **5 detik**, tampilan status **1 detik**. Identitas ini sesuai log lama;
pastikan heartbeat tersebut berasal dari GCS dan melewati radio SiK menuju sisi
sniff, bukan Pixhawk lokal atau jalur komunikasi lain. Catat arah/jalur aktual
pada `equipment_notes` atau `mark --note`.

Status yang tampil:
- `WAITING`: belum menerima heartbeat GCS yang sesuai; tidak otomatis dianggap LOST.
- `CONNECTED`: pernah menerima dan belum mencapai timeout pada arah yang diamati.
- `LOST`: >=5 detik sejak heartbeat GCS valid terakhir.
- `[HEARTBEAT_RECOVERED]`: heartbeat kembali setelah LOST; kehilangan sebelumnya tetap tercatat.

Contoh baris tampilan:

```text
HB GCS=(255, 190) CONNECTED umur=0.4s diterima=20 duplikat=2 diabaikan=0 LOST=0 pulih=0
```

Timer tetap bekerja saat RF terus masuk atau seluruh serial diam. Event dicetak
segera ketika teramati, terpisah dari refresh biasa. File event menyimpan waktu
batas timeout (`effective_elapsed_s`) dan waktu teramati (`elapsed_s`) beserta
keterlambatan pengamatan; jangan menyamakan keduanya dengan waktu putus RF fisik.

Jika HB terus `WAITING`, lihat jumlah `diabaikan` dan sumber pada summary/JSONL.
Ubah `heartbeat_source` sesuai GCS aktual bila berbeda. Nilai `"auto"` mengunci
ke heartbeat tipe GCS pertama (tetap memeriksa identitas tipe), bukan sembarang
heartbeat Pixhawk. Angka timeout lima detik tidak otomatis menandai zona praputus.

Dugaan duplikasi ditandai berdasarkan sumber, sequence, dan isi identik dalam
jendela 0,25 detik. Pesan tersebut tetap disimpan tetapi tidak memperbarui timer.
Pesan dengan sequence berbeda tetap diterima; ini pemeriksaan duplikasi singkat,
bukan jaminan mengetahui umur data internal radio atau semua replay jaringan.

Edit `settings.json` sebelum pengujian untuk mengganti baud, nomor run, lokasi,
cuaca, atau catatan perangkat. `duration: null` berarti merekam sampai dihentikan;
`source: null` berarti memilih pengirim radio pertama. Path `outdir` relatif
ditafsirkan terhadap folder `field_test/`.

Jika sudah berada dalam folder `/home/raspi/skripsi/field_test`, perintah
`python3 field_test.py` juga mulai merekam (gunakan Python/venv yang memiliki
dependensi). Subperintah lama tetap tersedia, termasuk dari peluncur utama:

```bash
python3 field_test.py record --baud 115200 --run 2
python3 field_test.py --help
```

Argumen eksplisit mengungguli pengaturan tersimpan untuk pemanggilan tersebut.
Penandaan jarak/kondisi tetap menggunakan `mark` dari terminal kedua sesuai langkah
3; pengaturan tersimpan menggantikan pengetikan opsi perekaman.

Semua contoh dijalankan dari `/home/raspi/skripsi`. Gunakan venv yang sudah ada:

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py --help
/home/raspi/skripsi/venv/bin/python -m unittest discover -s field_test/tests -v
```

Jika membuat lingkungan lain, dependensi tercantum di `requirements.txt`.
Grafik `--plot` memerlukan matplotlib (sudah ada pada venv yang diperiksa).
Analisis tanpa grafik hanya memakai standard library Python.

Satu perekam saja membuka port sniff. Hentikan skrip pembaca serial lain sebelum
menjalankan recorder. Program menggunakan exclusive lock serial Linux.
Pertahankan konfigurasi sniff yang sudah berhasil. Default baud **57600** mengikuti
laporan sukses 8 Oktober; gunakan `--baud` jika konfigurasi aktual berubah.

## 2. Mulai rekaman — terminal pertama

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py record \
  --port /dev/serial0 --baud 57600 \
  --config-id sik433-v1 --run 1 \
  --site "Gedung F FILKOM UB" --operator "Hansel" \
  --weather "isi cuaca dan kondisi angin aktual" \
  --equipment-notes "isi model/firmware radio, TX power, air rate, antena, tinggi dan orientasi aktual"
```

`--day` otomatis tanggal lokal Pi; periksa tanggal sebelum uji. Jika salah,
gunakan `--day YYYY-MM-DD` sesuai tanggal pengujian sebenarnya. Jangan menggunakan
tanggal berbeda untuk sesi yang sebenarnya diuji pada hari sama.

Program mencetak `SESI: /home/raspi/skripsi/field_test/data/<ID_SESI>`.
Catat/salin path ini. Output status setiap 1 detik meliputi jumlah sampel valid/
invalid, umur data radio, dan **umur heartbeat GCS yang terpisah**. Tanda RF tidak
segar berarti statistik radio tidak diterima, bukan otomatis RF putus.

Default sumber terkunci ke pengirim `RADIO_STATUS` pertama. Dalam log sukses
sebelumnya radio beridentitas `51:68`, tetapi jangan menganggapnya universal.
Lihat `[Sumber RF terkunci]` dan `summary.json`. Setelah identitas dikonfirmasi,
bisa menetapkannya eksplisit dengan `--source 51:68` pada sesi berikutnya.
`--local-side` default `unknown`: isi `uav` atau `gcs` hanya setelah memverifikasi
sisi radio yang menghasilkan pesan. RSSI lokal tidak otomatis berarti GCS.

`RADIO` lama juga direkam di JSONL, tetapi bukan sampel kedua. Jika memang hanya
pesan lama tersedia, gunakan `--radio-type RADIO` untuk seluruh rangkaian uji itu.
Jangan campur sumber/tipe berbeda dalam satu karakterisasi.

## 3. Tandai kondisi — terminal kedua

### Cara mudah: menu mark dan sesi otomatis

Biarkan recorder berjalan di terminal pertama. Di terminal kedua, dari
`/home/raspi/skripsi`, jalankan:

```bash
python3 field_test.py mark
```

Program memilih **satu sesi yang sedang direkam** dari folder data sesuai
`settings.json`, kemudian membuka menu berulang:

```text
1. Mulai bergerak
2. Menetap di titik pengukuran
3. Catat kondisi komunikasi
4. Catatan kejadian khusus
0. Keluar menu (recorder tetap berjalan)
```

- Saat mulai baseline, pilih **2**, isi jarak aktual, lalu kondisi. Pilih
  **2 Telemetri GCS normal/usable** hanya bila pembaruan telemetri memang normal;
  tulis bukti pengamatan singkat. Enter pada kondisi berarti **unknown**.
- Sebelum berpindah, pilih **1**. Posisi yang disimpan adalah titik asal terakhir;
  fase menjadi `move` dan kondisi `unknown`.
- Setelah tiba, pilih **2**, isi jarak baru, dan pilih kondisi berdasarkan pengamatan.
  Kondisi normal pada titik lama tidak diwariskan otomatis. Catatan boleh dikosongkan
  untuk pergerakan/titik unknown; program mengisi deskripsi tindakannya.
- Pilihan **3** menyimpan kondisi yang dipilih dan catatan pengamatan. Label `critical`
  hanya untuk zona praputus yang sudah dikonfirmasi, bukan dari RSSI rendah saja.
- Pilihan **4** menyimpan kejadian khusus dengan kondisi `unknown`, misalnya GCS ditutup
  atau kabel terlepas. Kondisi ini tetap berlaku sampai mark berikutnya.
- Status heartbeat ditampilkan dari snapshot recorder. Wi-Fi/SSH yang masih tersambung
  tidak membuktikan link telemetri SiK normal. LOST/pemulihan tetap dicatat otomatis.
- Mark tersimpan setelah pengisian selesai; lakukan segera saat perubahan terjadi.
  Setiap mark memulai segmen baru untuk analisis, termasuk mark catatan.
- **0/Ctrl+C** hanya keluar dari menu. Untuk menghentikan rekaman, Ctrl+C di terminal pertama.

Sesi dipilih sekali saat menu dibuka. Jika recorder berhenti, menu tidak beralih
diam-diam ke sesi lain. Folder sisa tanpa `summary.json` tidak otomatis dianggap aktif:
metadata harus berasal dari boot saat ini dan snapshot recorder segar (maksimal 10 detik).
Jika ada beberapa sesi aktif, tentukan ID secara eksplisit.

### Penulisan sesi lebih singkat

```bash
python3 field_test.py sessions
python3 field_test.py mark 20261027_205447_320412
```

`sessions` menampilkan maksimal 10 sesi terbaru beserta statusnya. Cukup salin **ID**,
tanpa path panjang. ID diselesaikan terhadap `outdir` pada `settings.json`.

- `active`: sesi sedang direkam; default untuk `mark` tanpa ID.
- `latest`: sesi terbaru, termasuk yang sudah selesai. Untuk sesi selesai gunakan
  mark langsung dengan `--at`, berdasarkan waktu rekaman yang benar.
- Path lengkap dan perintah mark lama tetap didukung.

Contoh mark langsung tanpa mengetik sesi dan koreksi sesi terakhir:

```bash
python3 field_test.py mark --distance 100 --phase hold --state usable --note "Pembaruan telemetri GCS normal di 100 m"
python3 field_test.py mark latest --at 240.5 --distance 100 --phase hold --state unknown --note "Anotasi dari catatan waktu; tiba di 100 m"
```

Perintah `analyze` juga menerima ID atau `latest`:

```bash
python3 field_test.py analyze latest --outdir field_test/results/hasil_baru --plot
```

### Perintah lengkap (tetap tersedia)

Terminal ini dapat berupa sesi SSH kedua ke Raspberry Pi. Semua perintah mark
menulis file pada Pi, tidak membuka port serial. Ganti `ID_SESI` di bawah.

### Baseline dan titik pengukuran

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py mark \
  field_test/data/ID_SESI --distance 100 --phase hold --state usable \
  --note "GCS: posisi/status telemetri terus diperbarui normal; observasi 30 detik"
```

Lanjutkan rekam minimal **60 detik** setelah mark (target >= 60 sampel pada ~1 Hz).
Jangan mengetik `usable` hanya karena RSSI terlihat tinggi; gunakan kriteria
observasi GCS pada `RENCANA_UJI.md`.

### Bergerak ke titik berikutnya

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py mark \
  field_test/data/ID_SESI --phase move --state unknown \
  --note "Bergerak dari 100 m menuju 300 m"
```

Saat sudah menetap dan kondisi dinilai:

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py mark \
  field_test/data/ID_SESI --distance 300 --phase hold --state usable \
  --note "GCS: pembaruan normal selama observasi; orientasi dan tinggi tetap"
```

### Zona praputus yang dikonfirmasi

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py mark \
  field_test/data/ID_SESI --distance 1500 --phase hold --state critical \
  --note "Titik terakhir masih mempertahankan komunikasi sebelum titik timeout; pasangan titik dan pengulangan dicatat"
```

Angka pada contoh merupakan contoh pengisian, **bukan hasil pengamatan**. Isi bukti
aktual. Tandai segera saat status berubah; label berlaku **mulai waktu mark**
sampai mark berikutnya, bukan mundur ke sampel sebelumnya.
Label `critical` dipakai untuk zona praputus sesuai prosedur penelitian, bukan
karena RSSI terlihat rendah atau umur heartbeat mencapai empat detik. Bila baru
menemukan pasangan titik sesudah lintasan, simpan dahulu jarak/fase/catatan dan
anotasikan interval yang didukung bukti menggunakan `--at` setelah sesi.

### Putus dan pulih

Event heartbeat LOST/pemulihan **sudah dicatat otomatis** di
`heartbeat_events.jsonl`. Perintah berikut opsional sebagai catatan operator;
tidak mengubah status monitor atau menggantikan event otomatis:

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py mark \
  field_test/data/ID_SESI --state lost --note "GCS disconnected; pembaruan berhenti >=5 detik"

/home/raspi/skripsi/venv/bin/python field_test/field_test.py mark \
  field_test/data/ID_SESI --phase move --state recovery --note "Kembali mendekat untuk pemulihan link"
```

Jarak diwarisi jika tidak diberikan. **Perubahan jarak mereset label menjadi
unknown jika --state tidak diisi**, agar label lama tidak melekat tanpa evaluasi.
Phase diwarisi jika tidak diisi; gunakan `--phase hold` eksplisit saat menetap.
Semua mark membuat segmen baru, termasuk mark catatan. Analisis membuang 3 detik
awal setiap segmen (`--settle-seconds`) untuk mengurangi sampel di batas label.
Settling ini hanya seleksi analisis karakterisasi, bukan penghapusan rekaman
mentah atau pengukuran latency. Untuk memeriksa segmen pendek secara deskriptif,
gunakan `analyze --settle-seconds 0` dan laporkan pilihan tersebut.

### Mengoreksi waktu berdasarkan catatan/video

Setelah sesi selesai, anotasi dapat ditambahkan:

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py mark \
  field_test/data/ID_SESI --at 240.5 --distance 1500 --phase hold --state critical \
  --note "Anotasi ulang dari video/catatan; onset teramati pada elapsed 240.5 s"
```

`--at` adalah detik sejak recorder dimulai, bukan waktu jam. Event asli tetap
tersimpan; jika waktu efektif sama, event terakhir menjadi acuan. Koreksi interval
dengan menambah mark awal dan mark akhir yang benar. Waktu retrospektif harus
didukung catatan; jangan merekonstruksi label hanya dari kurva RSSI. Semua anotasi
ulang ditandai `retrospective=true`.

## 4. Akhiri sesi

Tekan Ctrl+C pada terminal perekam. Tunggu pesan `Selesai`. Program menutup serial,
flush + fsync data utama, dan menulis `summary.json`. SIGTERM juga ditangani.
Kehilangan daya mendadak tidak menjamin seluruh buffer tersimpan; byte mentah dan
JSONL di-flush per detik, CSV per sampel. File yang belum memiliki summary bukan
sesi selesai untuk analisis; pertahankan berkas aslinya untuk pemulihan.

## 5. Berkas keluaran

| Berkas | Isi |
|---|---|
| `metadata.json` | Konfigurasi, tanggal, run, satuan, waktu awal, perangkat |
| `serial.bin` | Byte serial mentah untuk pemeriksaan parser ulang |
| `mavlink.jsonl` | Semua pesan dikenal, sysid/compid, sequence, isi asli, epoch/elapsed_s, klasifikasi heartbeat |
| `samples.csv` | Seluruh frame radio terpilih, raw, SNR valid, gap, `valid_radio`, `invalid_reason` |
| `heartbeat.csv` | Semua heartbeat, identitas/sequence, diterima/diabaikan/duplikat, gap, umur dan status |
| `heartbeat_events.jsonl` | CONNECTED/LOST/RECOVERED otomatis, sumber, waktu efektif dan teramati |
| `events.jsonl` | Anotasi manual jarak/fase/kondisi; event heartbeat tidak menimpa label operator |
| `live.json` | Snapshot status recorder setiap interval tampilan |
| `summary.json` | Counter pesan per sumber, BAD_DATA, gap, durasi, error |

RSSI/REMRSSI/noise/remnoise valid = raw 0–254; 255 adalah invalid/unknown.
`snr_local=rssi-noise`,
`snr_remote=remrssi-remnoise` juga **selisih raw**, cocok dengan kode `src/` saat ini.
Kolom `snr_*_est_db` = selisih raw / 1,9, mengikuti sniffer terdahulu. Kolom estimasi
ini tidak dipakai untuk fitting floor utama. Tidak ada konversi RSSI ke dBm tanpa
verifikasi perangkat. Frame dengan sentinel 255 tetap ada pada raw/JSONL/CSV,
ditandai `valid_radio=0`, dan kolom SNR turunannya kosong. Sampel invalid tidak
dipakai fitting. Nilai 0 tidak otomatis dianggap invalid. Rekaman lama tanpa
kolom validitas tetap didukung dan diperiksa raw-nya jika tersedia.

`rxerrors`, `fixed`, `txbuf`, dan gap disimpan sebagai diagnostik; bukan input
penentuan Hard Floor. Waktu monotonic dipakai untuk urutan dan gap; epoch untuk
mencocokkan catatan eksternal. Tidak mengklaim timestamp ini waktu pengukuran
internal radio atau bukti bahwa statistik remote selalu baru.

## 6. Analisis setelah pengujian

### Ringkasan hari pertama

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py analyze \
  field_test/data/SESI_HARI1_RUN1 \
  --outdir field_test/results/hari1_awal --plot
```

Direktori output harus baru agar hasil sebelumnya tidak tertimpa. Jika belum ada
>=30 sampel `usable` **dan** >=30 `critical`, program hanya membuat ringkasan dan
status `insufficient_labels`. Tidak menebak floor dari minimum seluruh rekaman.
`unknown`, `lost`, `recovery`, `move`, serta masa settling tidak digunakan fitting.
Interval mark lost tetap tercatat sekalipun jumlah sampelnya nol. Event LOST
otomatis tersedia terpisah pada analysis.json/REPORT.md, tanpa memaksa label
`critical` atau mengubah anotasi operator. Grafik memberi garis merah/biru
pada timeout/pemulihan. `N/A` pada monitor berarti rekaman lama belum memuatnya.

### Training dua hari, validasi hari ketiga

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py analyze \
  field_test/data/SESI_HARI1_RUN1 field_test/data/SESI_HARI2_RUN1 \
  --validation field_test/data/SESI_HARI3_RUN1 \
  --outdir field_test/results/karakterisasi_v1 --plot
```

Masukkan semua run training/validasi yang sesuai. Program menolak sesi duplikat,
hari training/validasi bertumpuk, satuan berbeda, dan config_id/sumber/tipe radio
yang tercampur. Jangan jalankan saat recorder masih aktif.

Hasil:
- `REPORT.md`: ringkasan dan evaluasi empat parameter, OR, AND, majority >=3/4.
- `points.csv`: per segmen/jarak/hari, jumlah sampel, durasi, min/median/p95/max.
- `analysis.json`: distribusi, alternatif kandidat p50/p75/p90/p95, per hari,
  input manifest SHA-256, serta statistik akuisisi.
- `hard_floor_candidate.json`: empat kandidat jika data berlabel cukup.
- `candidate_config.txt`: cuplikan konfigurasi dalam **raw/selisih raw**.
- `timeline_*.png`: grafik per sesi bila `--plot` digunakan.

### Metode kandidat (pilihan eksplisit untuk uji ini)

Default: `floor_p = P95(nilai_p pada sampel critical training)`.
Karena BAD jika nilai <= floor, persentil atas memilih batas yang mencakup sebagian
besar nilai zona berlabel tersebut. Ini pilihan kandidat operasional yang perlu
divalidasi terhadap normal dan data terpisah, bukan rumus universal dari publikasi.
Jangan menyebutnya nilai final otomatis.
Gunakan `--critical-percentile 90` bila protokol analisis menetapkan P90.
Alternatif persentil disajikan untuk sensitivitas; tetapkan pilihan menggunakan
training, kemudian kunci sebelum melihat hasil validasi.

Jika distribusi usable/critical bertumpuk kuat, satu ambang parameter itu mungkin
tidak dapat memisahkan kondisi. Periksa pula apakah REMRSSI/remote SNR tetap kuat
saat sisi lain kritis. Jangan menaikkan floor sembarang hanya agar semua parameter
terpicu. Evaluasi gabungan AND/OR/majority dilaporkan karena indikator berkorelasi.

Evaluasi menampilkan fraksi sampel usable yang terpicu dan critical yang terdeteksi.
Episode false trigger dihitung sebagai awal rangkaian sampel terpicu dalam segmen
usable; bukan jumlah switching hardware nyata. Tidak dihitung detection latency
dari label manual yang terlambat beberapa detik. Jangan menyatakan target 1 detik
proposal tercapai dari laporan karakterisasi ini.

## 7. Memeriksa log lama tanpa serial

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py inspect \
  logs/mavlink_20261008_113207.jsonl
```

Log tersebut dapat memverifikasi format dan statistik, tetapi tidak punya anotasi
jarak/kondisi yang cukup untuk menentukan floor. Perintah inspect tidak menghasilkan
floor. Pengujian perangkat lunak juga memeriksa parser v1/v2 dan recorder lewat
serial pseudo-terminal, sehingga bisa dilakukan tanpa radio terhubung.

## 8. Memakai hasil setelah validasi

Tinjau `RENCANA_UJI.md`, grafik, dan hasil hari terpisah. Kandidat yang dipilih
ditetapkan sebagai hasil karakterisasi **untuk konfigurasi dan lingkungan ini**.
`candidate_config.txt` menggunakan nama yang sama dengan `src/config.py`, tetapi
tidak otomatis mengubahnya. Saat mengintegrasikan nanti, pastikan sumber data
pipeline tetap sniff aktual dan satuan SNR tetap sama. Membagi SNR dengan 1,9
berarti floor SNR juga harus dibagi 1,9; jangan mencampur kedua skala.

## 9. Evaluator ALS dan replay offline (9 November 2026)

Perbaikan EWMA tersedia di `src/ewma.py`: threshold dari state sebelumnya,
perbandingan ketat `<`, baru update estimated/deviation, tanpa pembulatan untuk
keputusan. Sampel pertama hanya inisialisasi. Hard Floor tetap `<=` dan memakai
presisi penuh. Empat indikator memiliki state independen.

`src/evaluator.py` menggabungkan A=EWMA, B=Hard Floor, C=EWMA OR Hard Floor
per parameter, kemudian OR/AND/majority >=3/4. Hard Floor tidak punya override
di luar kombinasi. Baseline memperbarui state tetapi belum mengizinkan trigger.
Sampel tidak lengkap tidak mengubah state dan berstatus INCOMPLETE. Trigger
pertama dilatch hingga evaluator baru dibuat; latch ini **hanya keputusan logis**.

### Menjalankan log dengan parameter referensi

```bash
python3 field_test.py replay latest \
  --outdir field_test/results/replay_baru \
  --modes A --combinations OR AND MAJORITY --baseline-seconds 120
```

Perintah tidak membuka port serial, tidak mengirim GPIO/LoRa, dan tidak mengubah
data sumber. Setiap sesi harus selesai (`summary.json` tersedia). State direset
per sesi dan urutan semua sampel dipertahankan, termasuk sebelum mark pertama.
Baseline berdasarkan waktu **tidak otomatis membuktikan kondisi baseline normal**.

### Replay mengikuti waktu asli

```bash
python3 field_test.py replay ID_SESI --outdir field_test/results/replay_waktu_asli \
  --modes A --realtime --speed 1
```

Tanpa `--realtime`, komputasi dipercepat tetapi waktu logis hasil tetap `elapsed_s`
rekaman asli. Dengan `--realtime`, jeda mengikuti waktu asli, termasuk gap dan
event heartbeat tanpa sampel RF. `--speed 10` mempercepat sepuluh kali dan bukan
uji real-time 1:1. Heartbeat direplay dari event recorder, bukan direkonstruksi
ulang dari byte serial. Jika event heartbeat belum ada di format lama, konteks
heartbeat ditandai UNKNOWN. Tidak ada heartbeat buatan atau sampel RF pengisi gap.

### Mode B/C dan sweep parameter

```bash
python3 field_test.py replay ID_SESI --outdir field_test/results/replay_abc \
  --modes A B C --combinations OR AND MAJORITY --floors PATH_KANDIDAT.json

python3 field_test.py replay ID_SESI --outdir field_test/results/sweep_baru \
  --modes A --combinations OR AND MAJORITY --sweep
```

Mode B/C memerlukan JSON dengan `floors`, `units`, dan `config_id` yang sesuai
rekaman. Tidak otomatis mengambil angka simulator atau P95 jendela menjelang
heartbeat. `replay_floors.example.json` hanya contoh sintetis (config_id berbeda),
bukan kandidat lapangan siap pakai. JSON kandidat dari `analyze` dapat digunakan
setelah data dan metodenya ditinjau; berkas tersebut tidak otomatis tervalidasi.

`--sweep` memakai OFAT: ubah satu dari alpha/beta/u terhadap referensi. Pada
referensi 0.125/0.25/4 terdapat 9 set unik. Dengan tiga kombinasi ada 27 konfigurasi
Mode A; dengan A/B/C ada 81. Sweep tidak memilih pemenang otomatis dan tidak
menggunakan data hari evaluasi untuk tuning tanpa keputusan protokol terpisah.

Keluaran:
- `replay.json`: konfigurasi, ringkasan per sesi, konteks, dan manifest SHA-256 input.
- `summary.csv`: trigger pertama, jumlah keputusan BAD, konflik label/heartbeat.
- `decisions.csv`: trace penuh sampel, state sebelum/sesudah update, threshold,
  status per parameter dan latch; pada sweep hanya header agar hasil tidak membesar.
- `timeline.jsonl`: mark, event heartbeat, dan akhir sesi dalam urutan asli.
- `triggers.jsonl`: paling banyak satu LOGICAL_TRIGGER_ONLY per konfigurasi/sesi.
- `REPORT.md`: ringkasan deskriptif.

Heartbeat dan label operator hanya konteks, tidak menjadi trigger tambahan RF.
Remote nol tetap diproses sesuai format dan ditandai untuk peninjauan; bukan
jaminan kesegaran pengukuran. Konflik `usable` saat heartbeat LOST dihitung, bukan
dilabel ulang otomatis. Tidak dihitung latency fisik atau false positive final
karena t0, label, dan penerimaan LoRa belum tervalidasi.

Hasil awal pada empat lintasan 4 November tersedia di
`results/ewma_ofat_20261104_v1` (27 konfigurasi x 4 sesi) dan
`results/ewma_trace_20261104_201715_v1` (trace parameter referensi). Ini verifikasi
komputasi/deskripsi, bukan kesimpulan metode atau parameter terbaik.

### 9.1 Hard Floor operasional yang dikunci — HF-OPS-001

Atas keputusan pengguna pada 12 November 2026, tidak ada lagi pengambilan
lapangan tambahan khusus floor. Parameter untuk eksperimen B/C dikunci pada:

| Indikator | Floor | Satuan |
|---|---:|---|
| RSSI | 118,7 | raw |
| REMRSSI | 157,9 | raw |
| SNR lokal | 52,9 | selisih raw |
| SNR remote | 125,7 | selisih raw |

```bash
python3 field_test.py replay ID_SESI --outdir field_test/results/hf_ops_baru \
  --modes A B C --combinations OR AND MAJORITY \
  --floors field_test/hard_floor_operasional_v1.json
```

File memiliki status `operational_locked_not_independently_validated`; config_id
dan satuan tetap diperiksa. Default CLI tetap Mode A tanpa floor. Tidak mengubah
nilai debug simulator atau mengaktifkan perangkat fisik secara otomatis.

Dasar penetapan: P95 gabungan 63 sampel pada 10 detik sebelum heartbeat terakhir
sebelum episode LOST terpanjang per sesi, dari tujuh rekaman pilot/lintasan lama
dan baru. Ini proxy retrospektif, bukan zona praputus fisik yang sudah dikonfirmasi.
Data serta hash, pengecualian, overlap baseline, dan sensitivitas tersedia di
`results/hard_floor_operasional_v1/`. Pada 353 sampel proxy baseline, OR memenuhi
kondisi BAD pada 23,5%, AND 8,5%, majority 10,2%; angka ini bukan false activation
rate perangkat keras. Jangan mengklaim akurasi 95% atau optimum.

Pakai floor yang sama pada seluruh perbandingan B/C. Jika nilainya direvisi
atas arahan pengguna, buat versi baru dan catat data pemilihannya. Prosedur
karakterisasi per titik sebelumnya adalah rencana ideal/historis; perubahan
metode serta ketiadaan validasi independen harus dijelaskan pada naskah.

## 11. Pengujian sintetis berbasis log (PG-022)

Pengambilan lapangan SiK dinyatakan selesai oleh pengguna. Pengujian perangkat
langsung berikutnya dilakukan setelah LoRa terpasang. Untuk menguji respons
software, buat data turunan **SYNTHETIC_LOG_DERIVED** pada direktori hasil baru:

Versi berlaku (PG-059, data `sik433-v2`, sumber 3 run pengembangan saja; run evaluasi tidak dipakai):

```bash
python3 field_test.py synthetic \
  20261116_193158_003208 20261116_203018_895149 20261116_211914_807600 \
  --floors field_test/hard_floor_operasional_v2.json \
  --outdir field_test/results/synthetic_robustness_v2b_20261119
```

PG-061 menambah dua skenario `ramp_to_floor_slow` (0,3 raw/sampel) dan `ramp_to_floor_fast`
(1,2 raw/sampel): RSSI/REMRSSI turun linear sampai median baseline keempat indikator 15 raw di
bawah HF, lalu bertahan 60 sampel (tanpa pemulihan). Laju diambil dari pengukuran deskriptif
lapangan (Eval 1 / Eval 2), bukan hasil fitting. `floor_crossing_reference_s` = langkah pertama
ketika keempat median nominal <= HF; `response_vs_floor_reference_s` = trigger pertama − acuan
(negatif = lebih awal, wajar karena fluktuasi sampel menyentuh floor sebelum mediannya). Hasil 12
skenario lama identik dengan `synthetic_robustness_v2_20261119` (tanpa skenario ramp ke HF).

Arsip v1 (Tx 11 dBm, tidak dipakai sejak PG-027):

```bash
python3 field_test.py synthetic \
  20261112_210755_707242 20261112_212339_153618 20261112_213533_857329 \
  --floors field_test/hard_floor_operasional_v1.json \
  --outdir field_test/results/synthetic_robustness_20261112_v1
```

Gunakan nama output lain bila direktori tersebut sudah ada. Default: 12 skenario
per sumber dan 57 konfigurasi efektif (A27+B3+C27), tanpa memilih pemenang atau
mengubah floor. `--reference-only` membatasi ke sembilan konfigurasi referensi.

Pola diambil dari blok awal 0 m bertanda sampai batas lebih awal antara mark
bergerak dan heartbeat terakhir sebelum LOST pertama. Ini seleksi **pola fixture**,
bukan pembuktian seluruh blok normal atau gate heartbeat pada keputusan RF.
Sampel raw serta interval RF positif diulang/rebase, lalu RSSI/REMRSSI diangkat
dengan offset tetap agar baseline kontrol buatan tidak melintasi floor. Offset,
batas sumber, hash dan perubahan tiap skenario tercantum di manifest. SNR selalu
dihitung ulang dari raw; sentinel 255 tetap invalid, raw nol tidak otomatis invalid.

Baseline buatan default 360 RF: 180 warm-up dan 180 interval kontrol; diikuti
120 RF untuk injeksi/pemulihan. Ini spesifikasi fixture, bukan tambahan syarat
durasi baseline lapangan. `--baseline-samples` harus genap >=4. Skenario meliputi
kontrol tanpa injeksi, spike turun lokal, spike turun empat indikator, spike naik,
burst lima sampel, ramp 30 sampel, penurunan menetap 60 sampel, penurunan–pulih–
penurunan, gap RF 10 detik, tiga sentinel invalid, remote nol dan spike saat warm-up.
Spike ±40 raw; penurunan/ramp hingga 60 raw; bukan amplitudo gangguan yang telah
diukur sebagai model kanal fisik. Tiling juga menambah sambungan dan periodisitas.

Output: 36 pasang CSV/JSON berlabel sintetis untuk tiga sumber, `evaluations.csv`,
`scenario_summary.csv`, `manifest.json` dan `REPORT.md`. Data ini tidak ditempatkan
di `field_test/data`, tidak mengganti label/log asli, dan tidak dihitung sebagai
tambahan trial lapangan independen. Heartbeat dan penerimaan LoRa tidak dibuat-buat.

Trigger pertama tetap dilatch. Bila sudah memicu pada kontrol sebelum injeksi,
laporkan `BEFORE_INJECTION_LATCHED`; jangan reset agar injeksi tampak berhasil.
`injection_response_latency_s` hanya respons logis terhadap gangguan sintetis;
respons setelah injeksi bisa merupakan rebound. Kolom tersebut kosong untuk
pre-latch/tidak trigger serta pengujian gap/invalid/warm-up. Switching/total latency
fisik tetap kosong sampai ada pengujian LoRa nyata. Semua hasil, termasuk kontrol
yang terpicu dan konfigurasi tanpa deteksi, harus disertakan.

## 12. Probe LoRa SX127x via SPI (PG-039)

Dragino LoRa Shield di UAV disambung langsung ke SPI0 Pi (lihat docstring
`lora_sx127x.py` untuk wiring usulan). Lakukan wiring saat Pi mati. Probe hanya
membaca register (tidak memancar):

```bash
venv/bin/python field_test/lora_sx127x.py probe            # dengan pulsa RESET GPIO25, baca DIO0 GPIO24
venv/bin/python field_test/lora_sx127x.py probe --no-reset # bila RESET belum disambung
```

Berhasil bila `versions` stabil `0x12` dan `ok: true`. `0x00`/`0xFF` = cek MISO/SCK/NSS/catu/GND.

### 12.1 Driver TX dan penerima darat (PG-078)

Wiring aktual dan profil radio ada di docstring `lora_sx127x.py`
(390 MHz, SF10, BW 62,5 kHz, CR 4/5, CRC, sync 0x12, preamble 8, LDRO mati seperti LoRa.h, 20 dBm).

```bash
venv/bin/python field_test/lora_sx127x.py reset-test   # bukti RESET; tanpa TX
venv/bin/python field_test/lora_sx127x.py tx --trial 1 --count 10 --interval 2 --confirm-tx
```

`tx` MEMANCAR dan menolak jalan tanpa `--confirm-tx`; pasang antena 390 MHz dulu.
Paket ALS v1 = 17 byte (magic 0xA5, versi, trial, seq, t_ms, flags, 4 nilai SiK raw,
CRC16-CCITT), time-on-air ±659 ms (LDRO mati; ±742 ms saat LDRO aktif sebelum PG-079); log TX ke `logs/lora_tx_*.csv` (termasuk
durasi TX dan level DIO0 saat TxDone).

Penerima darat: `field_test/lora_rx_gnd/lora_rx_gnd.ino` (Arduino Uno + shield,
library LoRa Sandeep Mistry 0.8.0), versi 2: RX kontinu + polling DIO0; keluaran
Serial 115200 berupa baris `BOOT`, `RX` (status OK/BADLEN/BADMAGIC/BADCRC, `gap` seq
terlewat per trial), `RXERR` (CRC radio salah) dan `STAT` tiap 5 s (jumlah paket,
RSSI kanal min/max). Diagnosis register/RSSI: `field_test/lora_rx_diag/lora_rx_diag.ino`.

### 12.2 ALS live + LoRa di recorder (PG-081)

`field_test.py record` dapat menjalankan ALS live dengan konfigurasi terkunci
PARAM-OPS-001 (bawaan **C-AND**, Hard Floor HF-OPS-002 dicek SHA-256) dan
mengendalikan LoRa di thread terpisah (pembacaan SiK tidak terhambat TX ±660 ms).

Pintasan lapangan (memakai `settings.json` seperti `python3 field_test.py`):

```bash
python3 field_test.py uji1     # Uji 1 jangkauan: LoRa beacon sejak awal, trial otomatis 101, 102, ...
python3 field_test.py uji2     # Uji 2 switching: LoRa diam sampai trigger, trial otomatis 201, 202, ...
python3 field_test.py mark     # terminal kedua, sama seperti biasa
```

Nomor trial = trial terbesar di blok itu pada `data/*/metadata.json` + 1 (`--lora-trial N`
untuk menimpa). Bentuk panjang setara:

```bash
# Uji 1 (jangkauan): LoRa memancar sejak awal tiap 1 s; trigger ALS mengubah flag paket
python3 field_test.py record --lora beacon  --lora-trial 11 --confirm-tx
# Uji 2 (switching): LoRa diam sampai ALS C-AND memicu, lalu tiap 1 s sampai recorder ditutup
python3 field_test.py record --lora trigger --lora-trial 21 --confirm-tx
# ALS live saja tanpa memancar (log trigger logis)
python3 field_test.py record --als-config C-AND
```

- Mark tetap dari terminal kedua (`python3 field_test.py mark`). **Mark move pertama
  mengakhiri warm-up**: N = sampel RF valid sejak HEARTBEAT_CONNECTED, warm-up floor(N/2)
  (aturan EVAL-PROT-001, sama dengan replay validasi). Keputusan BAD di [base, move)
  = trigger logis FP_NORMAL; paket fisik baru dikirim saat move dan diberi flag RETRO 0x04.
- Flag paket: 0x01 BEACON, 0x02 ALS_TRIGGER, 0x04 RETRO. Isi SiK = RSSI/REMRSSI/noise/remnoise
  raw RADIO_STATUS terakhir (255 bila belum ada).
- Berkas sesi tambahan: `als_live.jsonl` (START, ARMED, ALS_TRIGGER, LORA_FIRST_TRIGGER_TX, STOP)
  dan `lora_tx.csv` (per paket: seq, flags, `t_ms`, `tx_start_elapsed_s`, `tx_done_elapsed_s`,
  durasi TX, DIO0, nilai SiK, trigger logis/keputusan pada paket trigger pertama, payload).
- PG-112: `ALS_TRIGGER` (dan `STOP`, `summary.json` → `als_live.trigger_cause`) memuat `cause`:
  `penyebab` = EWMA / HARD_FLOOR / EWMA_DAN_HF / GABUNGAN (kombinasi diulang dengan EWMA saja
  dan HF saja), plus per indikator nilai, ambang EWMA, floor, `bad_oleh`. Terminal mencetak
  baris `penyebab: ...` saat trigger. Hanya pencatatan; keputusan ALS tidak berubah.
  `metadata.json` memuat manifest ALS/LoRa; `summary.json` memuat ringkasan `als_live`.
- Semua waktu Pi memakai `elapsed_s` monotonic sesi yang sama dengan `samples.csv`/heartbeat.
  `t_ms` di paket = elapsed Pi (ms) saat awal TX, untuk penyelarasan dengan log penerima.
- Kesetaraan: `tests/test_als_live.py` memutar 5 rekaman (3 pengembangan + 2 validasi) melalui
  logika live dan mencocokkan trigger pertama seluruh konfigurasi dengan hasil replay.
- Kalibrasi jam (K3, PG-085): saat recorder ditutup (Ctrl+C) di 0 m, mode `trigger` mengirim
  20 paket flag `0x08 CAL` tiap `--lora-interval` (seq melanjutkan paket uji, jam `t_ms` sama).
  `--lora-cal N` mengubah jumlahnya (0 = mati; bawaan 0 untuk `beacon`). Event `LORA_CAL_START/END`
  di `als_live.jsonl`. Paket CAL hanya untuk sinkron jam, bukan data uji.
- `--lora` selain `off` wajib `--confirm-tx` dan `--lora-trial`; interval minimal = time-on-air.
  Radio LoRa diperiksa (RegVersion 0x12 + configure) sebelum sesi dibuat.

### 12.3 Logger penerima laptop dan sinkron jam Pi–laptop (A5, PG-083)

Di lapangan Pi dan laptop berbeda jaringan, jadi jam disejajarkan memakai paket LoRa itu
sendiri. Belum diuji dengan perangkat nyata (hanya data sintetis di `tests/test_lora_sync.py`).

1. **Di laptop GCS** (Python 3.8+ dan `pip install pyserial`; cukup salin satu berkas
   `lora_rx_logger.py`). Jalankan **sebelum** Pi memancar, karena membuka port me-reset Uno
   (tunggu baris BOOT):
   ```bash
   py lora_rx_logger.py --list          # cari port Uno, mis. COM5
   py lora_rx_logger.py --port COM5     # tulis lora_rx_<waktu>.csv; Ctrl+C untuk berhenti
   ```
   Tutup Serial Monitor Arduino lebih dulu (port hanya bisa dibuka satu program). Tiap baris
   Uno disimpan apa adanya + `host_wall_epoch` (jam laptop yang sama dengan tlog Mission
   Planner) dan `host_mono_s`. Berkas lama tidak pernah ditimpa.
2. **Di Pi**, sesudah sesi, salin CSV laptop lalu:
   ```bash
   venv/bin/python field_test/lora_sync.py --rx lora_rx_<waktu>.csv \
       --tx field_test/data/<sesi>/lora_tx.csv --out-dir field_test/results/sync_<sesi>
   ```
   `--tx` juga menerima `logs/lora_tx_*.csv` dari `lora_sx127x.py tx`. Keluaran (folder baru):
   `sync_summary.json` (per trial: offset, drift ppm, residual, paket hilang/duplikat/isi tidak
   cocok, peringatan jam laptop loncat) dan `sync_packets.csv` (per paket: `t_tx_pi_s`,
   `host_wall_epoch`, `t_rx_pi_s`, residual, RSSI/SNR paket).

Model: `h_rx = t_tx + ToA + offset + drift·t_tx`, ToA 659,5 ms; `t_tx = t_ms/1000` = elapsed Pi
saat awal TX. Fit per trial (t_ms mulai 0 per run), pencilan > max(3·MAD, 20 ms) dibuang lalu
fit ulang. Jarak tidak berpengaruh (propagasi ±1 µs), sehingga setiap paket yang diterima
adalah sampel sinkron. Batas: keterlambatan tetap Uno + Serial + USB (ε, beberapa ms) masuk ke
offset dan tidak terukur terpisah; tanpa satu pun paket diterima (mis. Uji 2 tanpa trigger)
jam tidak dapat disejajarkan; waktu di luar rentang paket memakai ekstrapolasi fit.
Fungsi `pi_to_host`/`host_to_pi` dipakai untuk memetakan tlog MP ke elapsed Pi.

### 12.4 Ground truth SiK putus (PG-088)

`field_test/sik_cutoff.py` menentukan putus SiK per run sesuai LORA-PROT-001 §2: Pi
LOST **dan** tlog Mission Planner tanpa telemetri UAV bersamaan ≥ 10 s; putus pertama =
yang mulai sesudah mark move pertama. Jam tlog (laptop) dipetakan ke jam Pi dengan hasil
`lora_sync.py`. Pesan radio SiK (RADIO_STATUS/compid 68) dan GCS (sysid 255) tidak
dihitung sebagai telemetri UAV; sysid UAV dideteksi dari HEARTBEAT (bisa ditimpa
`--uav-sysid`).

```bash
venv/bin/python field_test/sik_cutoff.py --session field_test/data/<sesi> \
    --tlog "<tanggal jam>.tlog" --sync field_test/results/sync_<sesi>/sync_summary.json \
    --out-dir field_test/results/cutoff_<sesi>
```

Keluaran: `cutoff_summary.json` (putus pertama, semua putus, selang tlog kosong,
peringatan ekstrapolasi/censored) dan `pi_lost_episodes.csv` (tiap LOST Pi dengan alasan
`PUTUS`, `KEDIP_<10s`, atau `LOST_TANPA_TLOG_KOSONG`). Bila MP tersambung ulang di
tengah run, berikan semua tlog run itu ke `--tlog`.
