# Verifikasi perangkat lunak

Dilakukan pada Raspberry Pi menggunakan venv proyek, 15 Oktober 2026.

## Pengujian otomatis

```bash
/home/raspi/skripsi/venv/bin/python -m unittest discover -s field_test/tests -v
```

Hasil: **11 tests, OK**. Mencakup:

- Pemisahan satuan raw, selisih raw, dan estimasi dB.
- Parser MAVLink v1/v2 dan resinkronisasi setelah byte tidak valid.
- RADIO/RADIO_STATUS tidak dihitung ganda, pengirim berbeda tidak dicampur.
- Durasi lost tanpa sampel tetap tercatat tanpa nilai nol buatan.
- Floor dibentuk dari critical training, tidak dari validation/lost.
- Sesi tanpa label critical tidak menghasilkan kandidat.
- Penolakan validasi hari sama serta satuan berbeda.
- Eksklusi move dan settling.
- Anotasi retrospektif dan reset label saat jarak berubah.
- Majority minimal 3/4 dan perbedaan episode vs jumlah sampel terpicu.
- CLI perekam melalui pseudo-terminal: data diterima, file/summary ditutup,
  dan tidak ada byte dikirim ke ujung radio virtual.
- Pembuatan grafik PNG dari fixture analisis (dalam salah satu tes di atas).

Semua data sintetis tes dibuat dalam direktori sementara `/tmp/opencode` dan
dibersihkan. Tes tidak membuka `/dev/serial0` dan tidak mengakses radio fisik.

## Pemeriksaan log nyata sebelumnya

```bash
/home/raspi/skripsi/venv/bin/python field_test/field_test.py inspect \
  logs/mavlink_20261008_113207.jsonl
```

Hasil cocok dengan laporan pengujian lama:

| Parameter | n | Min | Max | Rata-rata |
|---|---:|---:|---:|---:|
| RSSI raw | 27 | 130 | 145 | 138,4074 |
| REMRSSI raw | 27 | 166 | 174 | 170,1481 |
| SNR lokal selisih raw | 27 | 56 | 73 | 66,0370 |
| SNR remote selisih raw | 27 | 115 | 124 | 119,6296 |

Log memiliki 27 RADIO dan 27 RADIO_STATUS; statistik hanya mengambil RADIO_STATUS.
Log lama tidak memiliki label kondisi/jarak lapangan yang diperlukan, sehingga
tidak dipakai menetapkan Hard Floor.

Verifikasi ini memastikan perilaku software pada input uji dan format log lama.
Penerimaan serial perangkat aktual pada sesi berikutnya diperiksa saat baseline
sebelum rangkaian karakterisasi dimulai.

## Pembaruan 26 Oktober 2026 — perekam versi 2

Perintah pengujian sama seperti di atas. Hasil: **28 tes lulus**. Pengujian
tambahan memverifikasi:

- Belum pernah mendapat heartbeat tetap WAITING, bukan LOST.
- Batas tepat lima detik, satu event per kehilangan, dan pemulihan.
- Kedatangan heartbeat setelah batas tidak menghapus episode timeout.
- Heartbeat Pixhawk lokal dan GCS sumber lain tidak menjaga timer GCS terpilih.
- Duplikasi sumber/sequence/isi dalam jendela singkat tidak memperbarui timer.
- Pemilihan GCS otomatis, sequence wrap, dan override pengaturan tersimpan.
- Raw sentinel 255 tetap diarsipkan, SNR turunannya kosong dan fitting mengecualikannya.
- Pembaca mendukung CSV lama tanpa kolom validitas serta rekaman versi baru.
- Event otomatis heartbeat tidak menimpa anotasi manual atau menjadi label critical.
- Serial virtual: statistik RF/Pixhawk terus masuk sementara heartbeat GCS berhenti;
  timeout dan pemulihan tetap tercatat.
- Serial virtual: seluruh byte berhenti setelah heartbeat pertama; timeout tetap bekerja.
- Semua uji serial virtual memeriksa tidak ada byte yang ditransmisikan recorder.

Pemeriksaan ulang log `logs/mavlink_20261008_113207.jsonl` menghasilkan statistik
yang sama: 27 RADIO_STATUS, RSSI rata-rata 138,4074 dan REMRSSI 170,1481, tanpa
invalid radio. Rekaman lama tidak ditulis ulang.

Pembaruan ini belum mengubah evaluator EWMA, replay real-time, atau switching LoRa.
Uji software tidak membuka port perangkat fisik; baseline radio aktual dilakukan
operator sebelum pengambilan data lapangan.

## Pembaruan 27 Oktober 2026 — menu mark dan ID sesi singkat

Perintah pengujian tetap sama. Hasil: **36 tes lulus** (28 sebelumnya dan
8 tes pemilihan sesi/menu). Mencakup:

- Pemilihan sesi aktif, mengabaikan sesi selesai serta folder sisa dengan snapshot lama.
- Beberapa sesi aktif harus dipilih eksplisit; tanpa sesi aktif tidak menebak sesi lama.
- Metadata dari boot berbeda tidak dianggap sesi aktif.
- Menu menetap → bergerak → menetap menyimpan fase/jarak dengan benar, tanpa mewarisi
  label usable ke perpindahan atau titik yang belum dinilai.
- CLI mark tanpa ID memilih sesi aktif; masukan jarak menerima koma desimal dan
  menolak nilai negatif/nonfinite.
- ID pendek dan path lengkap tetap mendukung anotasi retrospektif.
- Ctrl+C saat mengisi tidak menulis mark setengah jadi.
- Recorder yang berhenti saat pengisian tidak menerima mark dari menu tersebut.

Smoke check peluncur `field_test.py sessions --limit 4` dari `/home/raspi`
berhasil menampilkan ID dan membedakan sesi selesai dengan sesi tidak aktif.
Data pengujian lapangan yang sudah ada tidak ditulis ulang. Tes penulisan mark
menggunakan folder sementara; tidak membuka radio fisik.

## Pembaruan 9 November 2026 — evaluator ALS dan replay

Perintah pengujian tetap sama. Hasil: **55 tes lulus** (36 sebelumnya dan
19 tes evaluator/replay). Pengujian tambahan memverifikasi:

- Threshold EWMA berasal dari state sebelumnya; update estimated/deviation sesuai
  persamaan, sampel pertama tidak terdeteksi, sinyal konstan tidak BAD.
- Perbandingan EWMA `<` dan Hard Floor `<=`, termasuk beda nilai di bawah 0,01
  tanpa pembulatan yang dapat mengubah keputusan.
- Seluruh 16 pola BAD diuji untuk OR, AND, majority; Hard Floor tidak override AND.
- Mode A/B/C, baseline belum armed, latch satu kali, dan state baru per percobaan.
- Sampel tidak lengkap/nonfinite tidak mengubah state estimator.
- Replay tanpa membuka serial; heartbeat LOST sendiri tidak memicu RF.
- Scheduler diuji dengan clock terkontrol: jeda asli, gap, dan ekor tanpa RF terjaga.
- Kompatibilitas raw invalid/rekaman lama, validasi floor/config_id/satuan,
  larangan menimpa output atau menulis hasil ke data sumber.
- Sweep OFAT, reset state antarsesi, CLI dari cwd lain, dan demo simulator main
  memakai evaluator yang sama tanpa DSRA.

Replay deskriptif pada empat lintasan utama 4 November berhasil:

- `results/ewma_ofat_20261104_v1`: 27 konfigurasi Mode A x 4 sesi = 108 ringkasan.
- `results/ewma_trace_20261104_201715_v1`: parameter referensi dengan OR/AND/majority.
  Pada baseline waktu 120 detik, OR pertama terpicu di t=163,465 s; AND/majority
  tidak terpicu. Saat OR terpicu, heartbeat sudah LOST dan label manual usable.
  Terdapat 129 sampel usable saat heartbeat LOST serta 410 sampel remote nol.

Hasil tersebut bukan penetapan false positive, latency, atau konfigurasi terbaik.
Baseline sesi terakhir sudah mencakup kehilangan; kondisi normal, kesegaran
statistik, serta arah pengamatan belum terkonfirmasi memadai. Mode B/C diuji
dengan fixture sintetis, tidak menggunakan floor lapangan yang belum ditetapkan.
Opsi `--realtime` berhasil diuji dengan scheduler virtual dan smoke CLI berskala
waktu; validasi timing perangkat keras 1:1 dan output LoRa masih belum dilakukan.

## 12 November 2026 — penguncian parameter Hard Floor operasional

Atas arahan pengguna, HF-OPS-001 dihitung dan dikunci dari tujuh rekaman/63 sampel:
RSSI 118,7; REMRSSI 157,9; SNR lokal 52,9; SNR remote 125,7. Definisi, pemilihan,
overlap, serta batas validasinya ada di `../PROGRES_SKRIPSI.md` bagian 9.4 dan
`results/hard_floor_operasional_v1/`.

Pemeriksaan parameter, bukan percobaan fisik baru:
- P95 dihitung dari sampel gabungan, tidak merata-ratakan tujuh P95.
- Semua 63 sampel jendela memiliki REMRSSI nonnol. Input metadata mempunyai
  config_id/satuan/sumber nominal yang sesuai; catatan setelan fisik tetap terbatas.
- Nilai nominal satu desimal tidak mengubah perbandingan pada sampel terpilih
  serta baseline dibanding hasil interpolasi.
- Seluruh 319 hash rekaman sumber tetap identik; raw dan label tidak ditulis ulang.
- Berkas JSON berhasil digunakan CLI replay pada sesi `20261112_001430_075596`,
  sembilan konfigurasi A/B/C x OR/AND/majority, masing-masing 719 sampel, tanpa
  serial/GPIO/LoRa. Hasil: `results/replay_hf_ops001_20261112_001430_v1/`.
- Baseline replay memuat LOST dan label tidak lengkap; respons replay bukan
  latency atau false positive tervalidasi.

Tidak ada perubahan fungsional evaluator dalam penguncian ini; bukti 55 tes
software tetap hasil eksekusi sebelumnya, bukan tes yang dijalankan ulang di sini.
HF-OPS-001 merupakan parameter operasional yang dipilih, bukan hasil validasi
independen/optimal atau bukti putus RF pada angka tertentu.

## 12 November 2026 — PG-022: pengujian sintetis log-derived

Pengambilan lapangan SiK ditutup sesuai arahan pengguna; praktik perangkat
berikutnya dilakukan setelah LoRa terpasang. Hasil pengujian software terbaru:
**63 tes lulus** melalui perintah unittest di atas, termasuk delapan tes baru
generator/provenans, SNR dari raw, sumber sebelum HB terakhir, gap tanpa RF
buatan, sentinel invalid vs remote nol, voting spike lokal, warm-up dan latch.

Perintah `synthetic` yang didokumentasikan di README bagian 11 berhasil membuat
36 dataset dari tiga pola log, 57 konfigurasi efektif per dataset, total
**2.052 evaluasi**. Hasil `results/synthetic_robustness_20261112_v1/` berlabel
SYNTHETIC_LOG_DERIVED. Baseline ditile dan diangkat dengan offset yang tercatat;
ini kontrol buatan, bukan pengukuran RF baru atau validasi independen.

- 41 hash input/kode/HF tetap cocok, termasuk 27 berkas asli tiga sesi.
- 36 CSV/17.250 baris diperiksa label, waktu, rentang raw dan konsistensi SNR.
- Seluruh evaluasi maksimal satu trigger pertama dan tidak memicu saat
  warm-up/invalid; kolom latency LoRa fisik tetap kosong.
- Kontrol 52/171 kombinasi-sumber memicu tanpa injeksi (A26/C26), sementara
  B tidak memicu. Hasil ini dipertahankan, bukan disembunyikan agar semua lolos.
- Pre-latch tidak direset sebelum injeksi. Respons rebound, tidak trigger,
  serta perubahan setelah gap/invalid juga dilaporkan.

Angka kasus matriks bukan jumlah unit test atau ulangan lapangan independen.
`injection_response_latency_s` hanya respons terhadap injeksi buatan yang waktunya
diketahui; tidak mengganti metrik lapangan atau membuktikan target latency fisik.
