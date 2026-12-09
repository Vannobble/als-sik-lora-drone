"""Palet warna baku untuk SEMUA grafik uji (keputusan pengguna 30 Nov 2026).

Sumber: set grafik Uji 2 (`grafik_uji2_run*_20261125`, `grafik_uji2_run3_20261126`).
Grafik baru wajib mengimpor modul ini, bukan mendefinisikan warna sendiri:
    sys.path.insert(0, str(ROOT / "field_test/results"))
    from palet_grafik import *
"""

# Sinyal SiK
SIK_RSSI = "#257de0"      # nilai indikator / SiK RSSI (biru)
SIK_REMRSSI = "#00b894"   # SiK REMRSSI pada grafik LoRa vs SiK (hijau toska)
EWMA = "#f47230"          # ambang EWMA (oranye)
HF = "#191919"            # garis Hard Floor (hitam putus-putus (0, (5, 3)))

# LoRa
LORA = "#f47230"          # LoRa RSSI/PDR pada grafik 08 (oranye)
LORA_PT = "#f8b48f"       # titik tiap paket LoRa
LORA_AKTIF_01 = "#008a17"  # garis "LoRa mulai memancar" pada grafik 01 (hijau titik-titik)

# Kejadian
TRIG = "#6a4ce2"          # trigger ALS (ungu)
PUTUS = "#ec4647"         # putus SiK / heartbeat terakhir (merah); di grafik 08 garis putus = hitam
PUTUS_08 = "#191919"
HIPOTETIS = "#666666"     # garis/penanda hipotetis (abu-abu (0, (6, 2, 1, 2)))
KEJADIAN = "#191919"      # kejadian operator/perangkat (mark gedung, Uno reset): hitam (0, (3, 1, 1, 1))
MOVE = "#666666"          # mark mulai jalan: abu-abu titik (0, (1, 2))

# Arsiran
WARMUP = "#f2a600"        # alpha 0,10–0,12
LOST = "#9c9c9c"          # Pi LOST, alpha 0,22
PUTUS_SPAN = "#ec4647"    # putus SiK (Pi + tlog), alpha 0,18–0,20

# Linimasa 9 konfigurasi (grafik 05)
OK = "#257de0"            # trigger sebelum putus/heartbeat terakhir
FP = "#ec4647"            # FP_NORMAL (X) / telat
HYP = "#666666"           # hipotetis / antara heartbeat terakhir dan LOST

# Teks dan sumbu
TXT, SEC, GRID = "#191919", "#666666", "#e6e6e6"
