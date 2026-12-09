# Pemahaman sistem dan pekerjaan berikutnya

> Acuan progres/keputusan terbaru adalah `../PROGRES_SKRIPSI.md` di root proyek
> (`/home/raspi/skripsi/PROGRES_SKRIPSI.md`). File ini tetap sebagai catatan
> pendukung; bila status berubah, perbarui file utama terlebih dahulu.

**Pembaruan PG-005, 12 November 2026:** pengguna memilih tidak menambah pengujian
khusus untuk mendapatkan Hard Floor. Nilai operasional HF-OPS-001 sudah dikunci
di `hard_floor_operasional_v1.json`: 118,7 / 157,9 / 52,9 / 125,7. Metode
retrospektif dan overlap dijelaskan di panduan utama bagian 9.4. Rencana lintasan
karakterisasi di bawah adalah catatan awal sebelum keputusan itu, bukan tugas
aktif tambahan. Floor operasional tidak sama dengan validasi independen selesai.

## Sudah selesai secara offline

- Perekam pasif, timer heartbeat, validitas raw, menu mark, dan pemilihan sesi.
- EWMA dengan threshold state sebelumnya, `<`, update sesudah evaluasi, presisi penuh.
- Mode A/B/C, kombinasi OR/AND/majority, baseline, dan latch trigger logis.
- Replay cepat atau bertimestamp waktu asli, termasuk gap serta event heartbeat.
- Sweep alpha/beta/u OFAT, trace, manifest input, dan pemeriksaan konflik label.
- Tes software; lihat `VERIFIKASI.md`. Ini tidak menggantikan verifikasi perangkat.

## Tiga hal yang harus dibedakan

1. **Umur radio**: sejak RADIO_STATUS terakhir; radio lokal dapat tetap melapor
   ketika komunikasi antarradio bermasalah. Kedatangan frame bukan bukti semua
   statistik lokal/remote merupakan pengukuran baru yang segar.
2. **Umur heartbeat GCS**: acuan arah GCS menuju sisi sniff yang harus diverifikasi.
   LOST bukan bukti tunggal kegagalan RF; aplikasi, daya, dan kabel juga berpengaruh.
3. **Mission Planner**: persentase/tanda tersambung tidak sendirinya membuktikan
   telemetri segar dan komunikasi dua arah. Periksa perubahan data/timestamp nyata.

## Sebelum menambah lintasan: pemeriksaan dekat dengan perangkat

Belum dilakukan pada pekerjaan offline ini. Pada posisi tetap/dekat:

1. Konfirmasi sambungan RX Pi mengambil arah radio menuju flight controller dan
   identitas radio `51:68` benar pada konfigurasi aktual; jangan menganggap universal.
2. Buka Mission Planner, pastikan data benar-benar diperbarui; amati heartbeat Pi
   dan indikator remote bersamaan. Catat local_side hanya setelah terbukti.
3. Rekam beberapa menit tanpa mengubah jarak, aplikasi, atau daya. Bila Pi sudah
   LOST saat GCS masih menerima data, telusuri arah/routing/port dan aplikasi dahulu.
4. Bila melakukan Disconnect/Connect atau mencabut daya sebagai uji fungsi,
   mark 4 sebagai kejadian non-RF dengan waktu yang jelas. Pisahkan dari uji jarak.
5. Jangan mengubah timeout hanya agar tampilan Pi menyamai persentase GCS.

## Karakterisasi berikutnya

- Mulai titik rapat 0/20/40/60/80/100 m sebagai rencana awal, bukan klaim jangkauan.
- Baseline sekitar 2 menit; setelah mark menetap amati minimal 60 detik per titik.
- Mark 1 sebelum bergerak, mark 2 setelah tiba, mark 3 bila kondisi berubah,
  mark 4 untuk kejadian khusus. State usable memerlukan bukti pengamatan telemetri.
- Bila batas ditemukan, kembali mendekat dan ulangi bagian tersebut. Perapat
  titik di antaranya, bukan terus menambah jarak jauh setelah kehilangan.
- Rencana kerja awal: dua lintasan pergi-pulang pada hari pengembangan berikutnya,
  kemudian dua lintasan pada hari evaluasi berbeda. Ini bukan jaminan jumlah cukup;
  kecukupan bergantung konsistensi zona, kelengkapan pengamatan, dan variasi data.
- Data lama tetap disimpan. Label yang bertentangan ditinjau dari bukti, bukan
  otomatis diganti berdasarkan threshold yang hendak dicari.

## Hard Floor dan pemilihan EWMA

- P95 dari jendela 10 detik sebelum heartbeat terakhir adalah eksplorasi terdahulu,
  bukan metode final yang menggantikan zona praputus terkonfirmasi.
- Kandidat floor berasal dari sampel valid zona terakhir yang masih berkomunikasi
  sebelum titik timeout yang dikonfirmasi ulang. Periksa overlap terhadap normal.
- Pilih floor dan tuning EWMA hanya dari data pengembangan. Kunci sebelum membuka
  hasil hari evaluasi. Replay memungkinkan variasi parameter tanpa berjalan ulang
  untuk setiap kombinasi; data lapangan tetap harus memadai dan dapat ditafsirkan.
- Hasil replay saat ini tidak menetapkan floor final atau alpha/beta/u terbaik.

## Integrasi LoRa yang masih perlu perangkat

- Karakterisasi kanal SiK dilakukan tanpa pancaran LoRa. Bila LoRa sudah terpasang,
  pertahankan standby/sleep sebelum trigger; konfigurasi SiK/pemasangan dicatat.
- Firmware LoRa lomba lama mengirim saat data MAVLink tersedia, bukan menunggu ALS.
  Antarmuka Pi-pengendali dan gate/latch pengiriman harus diimplementasikan serta diuji.
- Latch Python saat ini hanya keluaran logis. Belum ada driver GPIO/UART aktivasi.
- Switching latency memerlukan trigger serta penerimaan pertama beridentitas sesi
  dan acuan waktu/offset terukur. Waktu satu siklus AL-LT-LN-BV-ST bukan latency itu.
- Standby tanpa pancaran tidak menimbulkan interferensi dari transmisi LoRa;
  pengaruh pemasangan/catu daya tetap diperiksa bila ada perubahan nyata.

## Kesimpulan saat ini

Implementasi dan verifikasi software offline dapat dilanjutkan tanpa lapangan,
tetapi sebab perbedaan pengamatan komunikasi, Hard Floor final, pemilihan metode,
serta keberhasilan dan latency LoRa tidak dapat dinyatakan selesai dari software saja.
