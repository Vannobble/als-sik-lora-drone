"""
config.py
Konfigurasi DEMO src/main.py (prototipe awal). TIDAK dipakai saat pengujian lapangan:
pengujian memakai field_test.py + field_test/settings.json (data MAVLink asli dari SiK),
dengan parameter terkunci di field_test/parameter_als_v2.json dan hard_floor_operasional_v2.json.

Jangan hard-code nilai konfigurasi di file lain -- semua parameter yang
mungkin berubah (serial, threshold, mode) harus lewat file ini.
"""

# =============================================================================
# DATA SOURCE
# =============================================================================
# "simulator" -> pakai data buatan di data_source.py, untuk uji pipeline
#                tanpa Pixhawk.
# "mavlink"   -> baca RADIO_STATUS nyata dari Pixhawk via TELEM2.
#
# Prinsip modular: HANYA baris ini yang perlu diubah saat Pixhawk tersedia.
# Seluruh layer processing (SNR, EWMA, Hard Floor, Decision, Logger)
# tidak bergantung pada DATA_SOURCE ini sama sekali.
DATA_SOURCE = "simulator"  # Demo; rekaman aktual memakai field_test.py, evaluasi log memakai replay.

# --- pengaturan khusus simulator (dipakai hanya jika DATA_SOURCE == "simulator") ---
SIMULATOR_SCENARIO = "gradual"  # "gradual" | "fluctuation" | "sudden"
SIMULATOR_SEED = None           # isi angka untuk hasil yang reproducible

# --- pengaturan khusus MAVLink (dipakai hanya jika DATA_SOURCE == "mavlink") ---
SERIAL_PORT = "/dev/serial0"    # Adapter diagnostik lama, bukan konfigurasi recorder field_test.
BAUDRATE = 115200               # Setelan adapter lama; recorder memakai field_test/settings.json.
HEARTBEAT_TIMEOUT = 10.0        # detik, waktu tunggu HEARTBEAT pertama

# =============================================================================
# SAMPLING / LOOP TIMING
# =============================================================================
# Interval dasar antar pembacaan sample saat kondisi link stabil.
# Hanya mengatur simulator; input MAVLink mengikuti sampel baru yang tersedia.
BASE_SAMPLING_INTERVAL_S = 0.5
BASELINE_SECONDS = 120.0        # Bentuk state; permintaan aktivasi belum diizinkan.

# =============================================================================
# EWMA JACOBSON
# =============================================================================
EWMA_ALPHA = 0.125
EWMA_BETA = 0.25
EWMA_U = 4

# =============================================================================
# HARD FLOOR
# =============================================================================
# PENTING: Nilai di bawah ini HANYA untuk debugging/pengujian pipeline dengan
# simulator. Nilai final HARUS diperoleh dari karakterisasi RF empiris
# menggunakan sistem nyata (uji jarak, uji lapangan) -- lihat briefing STEP 4/8.
# JANGAN memakai nilai ini sebagai acuan keputusan di lapangan.
HARD_FLOOR_RSSI = 40.0
HARD_FLOOR_REMRSSI = 40.0
HARD_FLOOR_SNR_LOCAL = 10.0
HARD_FLOOR_SNR_REMOTE = 10.0

# =============================================================================
# DECISION / COMBINATION MODE
# =============================================================================
# "AND"      -> semua parameter BAD baru switch
# "OR"       -> satu parameter BAD sudah switch
# "MAJORITY" -> mayoritas (>=3 dari 4) parameter BAD baru switch
COMBINATION_MODE = "OR"
DETECTION_MODE = "A"  # A=EWMA; B=Hard Floor; C=gabungan. Floor di atas hanya simulator.

# =============================================================================
# KOMPATIBILITAS ARSIP PROTOTIPE LAMA (tidak dipakai main/evaluator terbaru)
# =============================================================================
# Berkas dsra.py dipertahankan sebagai arsip; tidak ada sampling adaptif pada alur baru.
DSRA_E_MS = 500
DSRA_S_MS = 100

# =============================================================================
# LOGGING
# =============================================================================
CSV_LOG_DIR = "data"

# =============================================================================
# TERMINAL OUTPUT
# =============================================================================
# Jangan terlalu cepat, supaya dashboard tetap terbaca. Independen dari
# sampling interval aktual (logging tetap dilakukan setiap sample, hanya
# tampilan terminal yang dibatasi refresh rate-nya).
TERMINAL_REFRESH_INTERVAL_S = 0.5
