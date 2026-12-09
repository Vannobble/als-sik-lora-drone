"""
mavlink_reader.py
Tanggung jawab: membaca MAVLink dari Pixhawk (TELEM2) secara real-time.

Mengimplementasikan interface DataSource yang sama dengan
SimulatedDataSource (data_source.py), sehingga main.py tidak perlu tahu
apakah datanya dari simulator atau dari Pixhawk nyata.

Data utama  : RADIO_STATUS (rssi, remrssi, noise, remnoise) -- nilai RAW,
              TIDAK diubah/dinormalisasi di sini (lihat catatan skala di bawah).
Data pendukung: GLOBAL_POSITION_INT (latitude, longitude, altitude) -- hanya
              untuk logging, bukan input algoritma ALS. Diambil secara
              non-blocking/opportunistic (cache nilai terakhir yang diterima)
              supaya tidak memblokir pembacaan RADIO_STATUS.

CATATAN SKALA (PENTING, lihat briefing STEP 4/8):
  RADIO_STATUS.rssi/remrssi dari radio SiK biasanya berskala RAW 0-255,
  BUKAN 0-100 seperti pada SimulatedDataSource. Nilai di sini sengaja
  dibiarkan apa adanya (raw) -- normalisasi/kalibrasi Hard Floor harus
  dilakukan lewat karakterisasi empiris, bukan diasumsikan di kode ini.
"""

from datetime import datetime
from typing import Optional

from pymavlink import mavutil

from data_source import DataSource, LinkSample


class MavlinkReader(DataSource):
    """Sumber data ALS dari Pixhawk nyata via MAVLink (TELEM2)."""

    def __init__(self, port: str, baud: int, heartbeat_timeout: float = 10.0):
        print(f"[MAVLink] Menghubungkan ke {port} @ {baud} baud ...")
        self.master = mavutil.mavlink_connection(port, baud=baud)

        print(f"[MAVLink] Menunggu HEARTBEAT (timeout {heartbeat_timeout:.0f}s) ...")
        hb = self.master.wait_heartbeat(timeout=heartbeat_timeout)
        if hb is None:
            raise TimeoutError(
                f"Tidak ada HEARTBEAT dari {port} @ {baud} baud dalam "
                f"{heartbeat_timeout}s. Cek wiring TELEM2 (TX-RX menyilang), "
                f"power Pixhawk, baud rate (SERIALx_BAUD), dan apakah serial "
                f"port sudah diaktifkan di raspi-config."
            )

        print(f"[MAVLink] Terhubung! system={self.master.target_system} "
              f"component={self.master.target_component}")

        # cache posisi terakhir yang diketahui (data pendukung, opsional)
        self._last_lat: Optional[float] = None
        self._last_lon: Optional[float] = None
        self._last_alt: Optional[float] = None

    def _update_position_cache(self, msg) -> None:
        if msg.get_type() == "GLOBAL_POSITION_INT":
            self._last_lat = msg.lat / 1e7
            self._last_lon = msg.lon / 1e7
            self._last_alt = msg.relative_alt / 1000.0  # mm -> m (relatif terhadap home)

    def get_sample(self) -> LinkSample:
        # Kuras pesan non-RADIO_STATUS yang sudah menunggu di buffer (non-blocking)
        # sambil update cache posisi, sampai RADIO_STATUS ditemukan (baru blocking).
        while True:
            msg = self.master.recv_match(blocking=False)
            if msg is not None:
                self._update_position_cache(msg)
                if msg.get_type() == "RADIO_STATUS":
                    radio_msg = msg
                    break
            else:
                # buffer non-blocking kosong -> tunggu pesan berikutnya secara blocking
                msg = self.master.recv_match(blocking=True, timeout=5.0)
                if msg is None:
                    # tidak ada pesan sama sekali dalam 5 detik -> lanjut menunggu
                    continue
                self._update_position_cache(msg)
                if msg.get_type() == "RADIO_STATUS":
                    radio_msg = msg
                    break

        return LinkSample(
            timestamp=datetime.now().isoformat(timespec="milliseconds"),
            source="mavlink",
            rssi=float(radio_msg.rssi),
            remrssi=float(radio_msg.remrssi),
            noise=float(radio_msg.noise),
            remnoise=float(radio_msg.remnoise),
            latitude=self._last_lat,
            longitude=self._last_lon,
            altitude=self._last_alt,
        )

    def close(self) -> None:
        try:
            self.master.close()
        except Exception:
            pass
