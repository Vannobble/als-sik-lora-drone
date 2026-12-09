# Rencana uji karakterisasi Hard Floor

> **Pembaruan keputusan PG-005 (12 November 2026):** pengguna menghentikan
> pengambilan lapangan tambahan khusus penetapan floor dan memilih data yang
> sudah ada. HF-OPS-001 telah dikunci di `hard_floor_operasional_v1.json`.
> Dokumen ini mempertahankan rencana karakterisasi ideal sebelumnya sebagai
> riwayat/acuan, bukan tugas lapangan tambahan yang masih aktif. Metode
> retrospektif, nilai operasional, overlap, dan batas validasinya mengikuti
> `../PROGRES_SKRIPSI.md` bagian 9.4. Penguncian tersebut tidak berarti semua
> kriteria validasi dalam rencana lama sudah terpenuhi.

## A. Tujuan dan batas tahap ini

Menentukan kandidat batas empiris RSSI, REMRSSI, SNR lokal, dan SNR remote pada
**SiK 433 MHz** yang digunakan dalam penelitian. Radio utama tetap bekerja seperti
biasa. Recorder hanya mendengar serial; tidak mengaktifkan LoRa, melakukan
switching, atau mengubah laju stream radio. Akuisisi seluruh sampel pada laju asli
dipertahankan untuk karakterisasi; DSRA tidak diterapkan.

Luaran bukan sekadar empat angka: sertakan konfigurasi, definisi kritis, variasi
antartitik/hari, dan hasil validasi. Firmware radio, power, antena, air rate,
orientasi, tinggi, dan beban telemetri memengaruhi hasil; bila diubah, gunakan
`config-id` baru dan analisis terpisah.

## B. Rancangan pengambilan data

| Komponen | Rencana |
|---|---|
| Lokasi | Area terbuka Lapangan Pakisaji, sesuai proposal |
| Jarak acuan | 100, 300, 500, 1000, 2000, 3000, 4000 meter |
| Titik tambahan | Di antara titik terakhir masih berkomunikasi dan titik timeout heartbeat; dipersempit dan resolusi jaraknya dilaporkan |
| Baseline | 2 menit pada link dekat yang terbukti normal |
| Durasi tiap titik | 30 detik observasi awal + minimal 60 detik rekaman berlabel; target 120 detik dekat transisi |
| Laju pencatatan | Semua RADIO_STATUS asli, ukur median gap, jangan menganggap selalu 1 Hz |
| Pengulangan | Minimum tiga hari berbeda; target tiga lintasan/run per hari bila waktu memungkinkan |
| Pemisahan data | Hari 1–2 untuk karakterisasi/pemilihan kandidat, hari 3 sebagai validasi yang dikunci |
| Arah lintasan | Menjauh untuk karakterisasi utama; mendekat dicatat recovery/analisis terpisah |
| Kondisi kontrol | Konfigurasi fisik, power, beban stream, antena, orientasi/tinggi dibuat konsisten dan dicatat |

Jarak acuan adalah rencana, bukan syarat memaksakan seluruh titik. Jika pada
1000 m sudah kritis, ambil titik tambahan sekitar transisi tersebut; tidak perlu
menunggu 4000 m. Jika pada jarak terjauh yang dapat diuji semuanya masih usable,
hasilnya **belum mengidentifikasi Hard Floor**, bukan alasan menganggap minimum
rekaman sebagai floor. Catat jarak aktual dari instrumen/posisi lapangan, bukan
hanya jarak target. Pilih uji darat atau penerbangan sesuai pelaksanaan penelitian
dan tuliskan metode/tinggi aktual agar tidak mencampur kondisi propagasi.

## C. Definisi operasional sesuai rancangan terbaru

1. **Acuan LOST**: >=5 detik tidak menerima heartbeat GCS valid melalui link SiK
   menuju sisi sniff, setelah komunikasi pernah terkonfirmasi. Recorder memantau
   sumber yang tersimpan (default 255:190, tipe GCS 6/autopilot 8). Pastikan jalur
   ini benar-benar melewati RF. Default lima detik mengacu dokumentasi
   [ArduCopter GCS Failsafe](https://ardupilot.org/copter/docs/gcs-failsafe.html),
   bukan timeout universal MAVLink atau bukti sebab kegagalan pasti RF.
2. **usable**: interval komunikasi konsisten pada pengamatan, sesuai baseline
   dan di luar zona batas teridentifikasi.
3. **critical / zona praputus**: titik/segmen terakhir yang masih mempertahankan
   komunikasi sebelum batas kehilangan pada lintasan yang dikonfirmasi lewat
   pengulangan. Cari pasangan titik masih tersambung–timeout dan perapat titik.
   Label ini bukan prediksi pasti setiap sampel akan segera diikuti putus.
4. **unknown**: belum terkonfirmasi atau masih transisi/meragukan. Sebelum
   heartbeat GCS pertama, monitor tetap WAITING dan tidak membuat LOST buatan.
5. **recovery**: catatan fase pemulihan; event heartbeat yang kembali setelah
   LOST dicatat otomatis tanpa menghapus kehilangan sebelumnya.

Tidak ada ambang empat detik untuk critical dan tidak dipakai aturan lama
"jeda 1–3 detik dua kali". Heartbeat adalah acuan, bukan trigger LoRa atau
pemberi label critical otomatis. Tampilan CONNECTED hanya menyatakan belum
timeout pada arah GCS→sisi sniff; tidak membuktikan kedua arah sempurna.

Recorder menyimpan kejadian otomatis di `heartbeat_events.jsonl`; `events.jsonl`
tetap anotasi operator. Catat jarak dan fase sejak awal. Jika zona praputus baru
dikonfirmasi sesudah lintasan, anotasikan interval berdasarkan bukti waktu/titik
yang tersedia dengan `mark --at`, tanpa menebak dari kurva RSSI saja.

GCS dimatikan, kabel terlepas, radio restart, dan perubahan konfigurasi dicatat
sebagai kejadian non-RF, bukan batas jangkauan. Dugaan heartbeat duplikat tetap
tersimpan tetapi tidak memperbarui timer bila sequence dan isi sama dalam
jendela singkat. Waktu event membedakan batas lima detik dan waktu software
mengamatinya; bukan timestamp internal radio atau onset fisik yang diketahui pasti.

## D. Urutan setiap hari/run

### Sebelum mulai

- Isi lembar konfigurasi dan cuaca. Periksa tanggal Pi dan kapasitas media simpan.
- Pastikan telemetri GCS normal pada baseline, serta port/baud sniff sama seperti
  konfigurasi yang berhasil. Satu proses saja membaca serial.
- Mulai `record`. Konfirmasikan sampel bertambah dan pengirim radio benar.
- Konfirmasikan HB CONNECTED, sumber GCS benar, dan umur heartbeat diperbarui.
  Jika WAITING, periksa sumber/tipe pada JSONL; jangan berangkat dengan menganggap
  status WAITING berarti link sudah terkonfirmasi.
- Catat waktu mulai, ID sesi, identitas operator, konfigurasi radio dan antena.
- Rekam baseline 2 menit; `mark ... --distance ... --phase hold --state usable`.

### Tiap titik

1. Saat berpindah: mark `move/unknown`.
2. Setelah menetap: mark `hold/unknown` dengan jarak aktual dan catatan posisi.
3. Observasi komunikasi dan monitor heartbeat. Mark usable/unknown sesuai bukti;
   konfirmasikan zona praputus melalui pasangan titik/pengulangan, bukan RSSI.
4. Rekam minimum 60 detik setelah mark; dekat transisi target 120 detik.
5. Jika kondisi berubah selama hold, buat mark baru; jangan mempertahankan label
   lama hanya demi memperoleh jumlah sampel.
6. Catat durasi, gangguan, cuaca/perubahan orientasi, dan penyebab sesi terganggu.
7. Lanjutkan titik rencana atau titik tambahan sekitar batas transisi.

### Ketika tidak ada sampel radio

Catat status GCS, umur statistik radio, dan umur heartbeat secara terpisah.
Statistik RF dapat berhenti sementara heartbeat tetap masuk, atau sebaliknya.
Recorder tetap memeriksa timeout heartbeat saat serial diam. Pastikan penyebabnya
bukan masalah titik sniff/kabel/perangkat. Jangan mengisi RSSI/noise/SNR kosong
dengan 0. Tidak ada pengukuran berarti tidak ada sampel untuk fitting.
Nilai terakhir sebelum putus boleh disajikan deskriptif dengan umur datanya,
tetapi tidak dianggap nilai saat putus.

### Akhir run/hari

1. Tandai recovery saat kembali mendekat; bila mengukur ulang usable, mark baru.
2. Hentikan recorder menggunakan Ctrl+C, catat path sesi dan jumlah sampel.
3. Periksa `summary.json`: error, BAD_DATA, sumber, gap dan jumlah RADIO_STATUS.
   Periksa juga valid_radio_samples, invalid_radio, serta heartbeat.loss_episodes,
   recoveries, dan event waktu efektif/teramati. Pemeriksaan header CSV/JSONL lama
   tetap didukung; jangan mengedit rekaman asli untuk menyamakan formatnya.
4. Salin seluruh folder sesi dan catatan/video GCS ke penyimpanan cadangan.
5. Jalankan analisis ringkasan, pastikan titik kritis benar-benar memiliki data.
6. Bila belum ada data critical, ulang pengambilan sekitar transisi pada run
   berikutnya. Jangan membuat label critical berdasarkan minimum data semata.

## E. Penentuan dan validasi kandidat

1. Gunakan titik hold berlabel usable/critical yang telah dikonfirmasi. Settling
   adalah seleksi karakterisasi; raw tetap disimpan dan awal kejadian tidak
   otomatis dibuang pada analisis latency. Sentinel invalid dikeluarkan fitting.
2. Tinjau grafik per parameter. Saring hanya interval yang punya alasan eksklusi
   tercatat (misal perangkat restart); pertahankan rekaman mentah dan audit anotasi.
3. Kandidat awal: persentil 95 tiap parameter pada sampel critical hari 1–2.
   Simpan distribusi per hari, serta alternatif P50/P75/P90/P95 untuk sensitivitas.
4. Periksa overlap dengan usable. Jika satu indikator tidak diskriminatif,
   laporkan keterbatasannya; jangan mengklaim masing-masing punya floor yang kuat.
5. Kunci metode/kandidat sebelum membuka hasil hari ketiga. Uji hari ketiga dengan
   floor yang sama; jangan memasukkan sampelnya ke pembentukan kandidat.
6. Laporkan fraksi sampel usable terpicu, fraksi critical terpicu, dan episode
   false trigger. Tinjau OR/AND/majority dengan konteks empat indikator berkorelasi.
7. Tetapkan keputusan menerima/menolak kandidat berdasar kebutuhan penelitian
   dan arahan dosen; paket tidak menetapkan batas false positive yang tidak
   disebut proposal. Bila memilih ulang setelah melihat validasi, perlu hari
   validasi baru agar evaluasi tetap independen.

Minimum 30 sampel per kelas dalam software hanyalah batas kecukupan teknis awal;
bukan jaminan ukuran sampel ilmiah. Sampel berurutan berkorelasi. Jumlah hari,
run, durasi critical, variasi kondisi dan ketimpangan jumlah sampel harus dilaporkan.
Pooling memberi bobot lebih pada interval panjang; gunakan tabel per hari/run
untuk memeriksa apakah satu sesi mendominasi hasil.

## F. Tabel yang dimasukkan ke laporan skripsi

1. Konfigurasi perangkat radio aktual (termasuk perubahan 2,4 GHz → 433 MHz).
2. Jarak, hari/run, tinggi/orientasi, status link, jumlah sampel dan durasi.
3. Min/median/P95/max empat parameter per titik/hari.
4. Empat kandidat floor, satuan raw, metode persentil, serta estimasi SNR dB
   bila digunakan dengan dasar konversi yang diverifikasi.
5. Distribusi/overlap usable–critical dan kurva terhadap waktu/jarak.
6. Evaluasi kandidat pada hari terpisah dan keterbatasan karakterisasi.

## G. Tahap lanjutan setelah karakterisasi

Selaraskan input pipeline dengan sniff pasif aktual; tetapkan satuan floor.
Kemudian lakukan tiga mode proposal (EWMA, Hard Floor, gabungan), eksperimen
AND/OR/majority dan α/β/u pada dataset yang sama. DSRA tidak digunakan.
Aktivasi Dragino, payload beacon, timestamp penerima, dan definisi onset degradasi
terukur diperlukan sebelum menguji target total latency <1000 ms. Hasil tahap
karakterisasi ini menyediakan floor/data, bukan pengganti eksperimen tersebut.
