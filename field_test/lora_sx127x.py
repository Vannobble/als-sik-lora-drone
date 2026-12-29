#!/usr/bin/env python3
"""Akses SX127x (Dragino LoRa Shield) dari Raspberry Pi lewat SPI.

Subperintah:
    probe       baca RegVersion/OpMode/frekuensi (tanpa tulis register, tanpa TX)
    reset-test  tulis FRF saat SLEEP, pulsa RESET, cek kembali ke bawaan (tanpa TX)
    tx          kirim paket identitas ALS (MEMANCAR; wajib --confirm-tx dan antena)

Wiring aktual (PG-077, terverifikasi probe 0x12):
    MISO  ICSP-1 -> GPIO9         SCK   ICSP-3 -> GPIO11
    MOSI  ICSP-4 -> GPIO10        GND   ICSP-6 -> GND
    NSS   D10    -> GPIO8 (CE0)   RESET D9     -> GPIO25
    DIO0  D2     -> GPIO24        catu  3V3 Pi -> 3V3 shield

Profil radio harus sama dengan penerima darat (`field_test/lora_rx_gnd/`):
390 MHz, SF10, BW 62,5 kHz, CR 4/5, header eksplisit, CRC radio aktif,
sync word 0x12, preamble 8, LowDataRateOptimize mengikuti LoRa.h (mati untuk
SF10/BW 62,5 kHz; harus sama dengan penerima, lihat PG-079).

Contoh:
    venv/bin/python field_test/lora_sx127x.py probe
    venv/bin/python field_test/lora_sx127x.py reset-test
    venv/bin/python field_test/lora_sx127x.py tx --trial 1 --count 10 --interval 2 --confirm-tx
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import struct
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

REG_FIFO = 0x00
REG_OP_MODE = 0x01
REG_FRF_MSB = 0x06
REG_FRF_MID = 0x07
REG_FRF_LSB = 0x08
REG_PA_CONFIG = 0x09
REG_OCP = 0x0B
REG_LNA = 0x0C
REG_FIFO_ADDR_PTR = 0x0D
REG_FIFO_TX_BASE_ADDR = 0x0E
REG_FIFO_RX_BASE_ADDR = 0x0F
REG_IRQ_FLAGS = 0x12
REG_MODEM_CONFIG_1 = 0x1D
REG_MODEM_CONFIG_2 = 0x1E
REG_PREAMBLE_MSB = 0x20
REG_PREAMBLE_LSB = 0x21
REG_PAYLOAD_LENGTH = 0x22
REG_MODEM_CONFIG_3 = 0x26
REG_SYNC_WORD = 0x39
REG_DIO_MAPPING_1 = 0x40
REG_VERSION = 0x42
REG_PA_DAC = 0x4D

EXPECTED_VERSION = 0x12  # SX1276/77/78/79 (RFM95/96/98)
FXOSC_HZ = 32_000_000
DEFAULT_FRF_HZ = 434_000_000  # nilai FRF bawaan setelah reset

MODE_LONG_RANGE = 0x80
MODE_LOW_FREQ = 0x08
MODE_SLEEP = 0x00
MODE_STDBY = 0x01
MODE_TX = 0x03
IRQ_TX_DONE = 0x08

DEFAULT_GPIOCHIP = "/dev/gpiochip0"
DEFAULT_RESET_GPIO = 25
DEFAULT_DIO0_GPIO = 24

MODE_NAMES = {0: "SLEEP", 1: "STDBY", 2: "FSTX", 3: "TX", 4: "FSRX",
              5: "RXCONTINUOUS", 6: "RXSINGLE", 7: "CAD"}

BW_CODES = {7800: 0, 10400: 1, 15600: 2, 20800: 3, 31250: 4, 41700: 5,
            62500: 6, 125000: 7, 250000: 8, 500000: 9}

# Paket ALS v1 (little-endian), 17 byte; harus sama dengan sketch penerima.
PACKET_MAGIC = 0xA5
PACKET_VERSION = 1
PACKET_FMT = "<BBHHIBBBBB"  # magic ver trial seq t_ms flags rssi remrssi noise remnoise
PACKET_BODY_LEN = struct.calcsize(PACKET_FMT)  # 15
PACKET_LEN = PACKET_BODY_LEN + 2  # + CRC16-CCITT
FLAG_BEACON = 0x01
FLAG_ALS_TRIGGER = 0x02
FLAG_CAL = 0x08  # paket kalibrasi jam di 0 m sesudah lintasan (K3, PG-085); bukan data uji
SIK_INVALID = 0xFF


@dataclass(frozen=True)
class LoRaConfig:
    frequency_hz: int = 390_000_000
    spreading_factor: int = 10
    bandwidth_hz: int = 62500
    coding_rate_denom: int = 5  # 4/5
    tx_power_dbm: int = 20
    preamble_len: int = 8
    sync_word: int = 0x12
    crc_on: bool = True

    @property
    def symbol_ms(self) -> float:
        return (1 << self.spreading_factor) / self.bandwidth_hz * 1000.0

    @property
    def low_data_rate_optimize(self) -> bool:
        # Sama persis dengan LoRa.h setLdoFlag() (aritmetika bilangan bulat) agar
        # cocok dengan penerima Uno: SF10/BW62,5k -> 1000 // (62500 // 1024) = 16,
        # bukan > 16, sehingga LDRO MATI (PG-079: Uno RegModemConfig3 = 0x04).
        sym_ms_int = 1000 // (self.bandwidth_hz // (1 << self.spreading_factor))
        return sym_ms_int > 16


class SX127x:
    """Pembungkus register. `spi` harus punya xfer2(list) -> list."""

    def __init__(self, spi):
        self.spi = spi

    def read_reg(self, addr: int) -> int:
        return self.spi.xfer2([addr & 0x7F, 0x00])[1]

    def write_reg(self, addr: int, value: int) -> None:
        self.spi.xfer2([addr | 0x80, value & 0xFF])

    def version(self) -> int:
        return self.read_reg(REG_VERSION)

    def frequency_hz(self) -> float:
        frf = ((self.read_reg(REG_FRF_MSB) << 16)
               | (self.read_reg(REG_FRF_MID) << 8)
               | self.read_reg(REG_FRF_LSB))
        return frf * FXOSC_HZ / (1 << 19)

    def set_frequency(self, hz: int) -> None:
        frf = round(hz * (1 << 19) / FXOSC_HZ)
        self.write_reg(REG_FRF_MSB, (frf >> 16) & 0xFF)
        self.write_reg(REG_FRF_MID, (frf >> 8) & 0xFF)
        self.write_reg(REG_FRF_LSB, frf & 0xFF)

    def set_mode(self, mode: int, low_freq: bool = True) -> None:
        self.write_reg(REG_OP_MODE, MODE_LONG_RANGE
                       | (MODE_LOW_FREQ if low_freq else 0) | mode)

    def configure(self, cfg: LoRaConfig) -> None:
        """Mode LoRa + profil radio; berakhir di STDBY. Tidak memancar."""
        if cfg.bandwidth_hz not in BW_CODES:
            raise ValueError(f"bandwidth tidak didukung: {cfg.bandwidth_hz}")
        if not 6 <= cfg.spreading_factor <= 12:
            raise ValueError("SF harus 6..12")
        if not 5 <= cfg.coding_rate_denom <= 8:
            raise ValueError("CR penyebut harus 5..8")
        low_freq = cfg.frequency_hz < 525_000_000
        # Bit LongRange hanya boleh diubah saat SLEEP.
        self.write_reg(REG_OP_MODE, MODE_SLEEP | (MODE_LOW_FREQ if low_freq else 0))
        self.set_mode(MODE_SLEEP, low_freq)
        self.set_frequency(cfg.frequency_hz)
        self.write_reg(REG_FIFO_TX_BASE_ADDR, 0x00)
        self.write_reg(REG_FIFO_RX_BASE_ADDR, 0x00)
        self.write_reg(REG_LNA, self.read_reg(REG_LNA) | 0x03)  # LNA boost HF
        self.write_reg(REG_MODEM_CONFIG_1,
                       (BW_CODES[cfg.bandwidth_hz] << 4)
                       | ((cfg.coding_rate_denom - 4) << 1))  # header eksplisit
        self.write_reg(REG_MODEM_CONFIG_2,
                       (cfg.spreading_factor << 4) | (0x04 if cfg.crc_on else 0))
        self.write_reg(REG_MODEM_CONFIG_3,
                       (0x08 if cfg.low_data_rate_optimize else 0) | 0x04)  # +AGC
        self.write_reg(REG_PREAMBLE_MSB, (cfg.preamble_len >> 8) & 0xFF)
        self.write_reg(REG_PREAMBLE_LSB, cfg.preamble_len & 0xFF)
        self.write_reg(REG_SYNC_WORD, cfg.sync_word)
        self._set_tx_power(cfg.tx_power_dbm)
        self.write_reg(REG_DIO_MAPPING_1, 0x40)  # DIO0 = TxDone
        self.set_mode(MODE_STDBY, low_freq)

    def _set_tx_power(self, dbm: int) -> None:
        """PA_BOOST seperti LoRa.h setTxPower (2..20 dBm)."""
        if not 2 <= dbm <= 20:
            raise ValueError("daya TX PA_BOOST harus 2..20 dBm")
        if dbm > 17:
            self.write_reg(REG_PA_DAC, 0x87)
            self.write_reg(REG_OCP, 0x20 | 17)  # OCP 140 mA
            level = dbm - 3
        else:
            self.write_reg(REG_PA_DAC, 0x84)
            self.write_reg(REG_OCP, 0x20 | 11)  # OCP 100 mA
            level = dbm
        self.write_reg(REG_PA_CONFIG, 0x80 | (level - 2))

    def start_tx(self, payload: bytes, low_freq: bool = True) -> None:
        if not 0 < len(payload) <= 255:
            raise ValueError("panjang payload harus 1..255")
        self.set_mode(MODE_STDBY, low_freq)
        self.write_reg(REG_IRQ_FLAGS, 0xFF)
        self.write_reg(REG_FIFO_ADDR_PTR, 0x00)
        self.spi.xfer2([REG_FIFO | 0x80, *payload])
        self.write_reg(REG_PAYLOAD_LENGTH, len(payload))
        self.set_mode(MODE_TX, low_freq)

    def lora_active(self, frequency_hz: int) -> bool:
        """False bila chip kembali ke bawaan (mode FSK/434 MHz) karena ter-reset."""
        return (bool(self.read_reg(REG_OP_MODE) & MODE_LONG_RANGE)
                and abs(self.frequency_hz() - frequency_hz) < 1000)

    def irq_flags(self) -> int:
        return self.read_reg(REG_IRQ_FLAGS)

    def clear_irq(self) -> None:
        self.write_reg(REG_IRQ_FLAGS, 0xFF)


def airtime_ms(payload_len: int, cfg: LoRaConfig) -> float:
    """Time-on-air LoRa (rumus datasheet SX127x, header eksplisit)."""
    sf = cfg.spreading_factor
    de = 1 if cfg.low_data_rate_optimize else 0
    crc = 1 if cfg.crc_on else 0
    num = 8 * payload_len - 4 * sf + 28 + 16 * crc
    n_payload = 8 + max(math.ceil(num / (4 * (sf - 2 * de))) * cfg.coding_rate_denom, 0)
    return (cfg.preamble_len + 4.25 + n_payload) * cfg.symbol_ms


def crc16_ccitt(data: bytes, crc: int = 0xFFFF) -> int:
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def encode_packet(trial: int, seq: int, t_ms: int, flags: int = 0,
                  sik=(SIK_INVALID,) * 4) -> bytes:
    """Paket identitas ALS v1; nilai SiK raw 0..255 (255 = tidak ada/invalid)."""
    body = struct.pack(PACKET_FMT, PACKET_MAGIC, PACKET_VERSION,
                       trial & 0xFFFF, seq & 0xFFFF, t_ms & 0xFFFFFFFF,
                       flags & 0xFF, *(int(v) & 0xFF for v in sik))
    return body + struct.pack("<H", crc16_ccitt(body))


def decode_packet(data: bytes) -> dict:
    if len(data) != PACKET_LEN:
        raise ValueError(f"panjang {len(data)} != {PACKET_LEN}")
    body, (crc,) = data[:-2], struct.unpack("<H", data[-2:])
    if crc16_ccitt(body) != crc:
        raise ValueError("CRC16 tidak cocok")
    magic, ver, trial, seq, t_ms, flags, r, rr, n, rn = struct.unpack(PACKET_FMT, body)
    if magic != PACKET_MAGIC or ver != PACKET_VERSION:
        raise ValueError("magic/versi salah")
    return {"trial": trial, "seq": seq, "t_ms": t_ms, "flags": flags,
            "sik_rssi": r, "sik_remrssi": rr, "sik_noise": n, "sik_remnoise": rn}


def decode_op_mode(value: int) -> dict:
    return {
        "raw": f"0x{value:02X}",
        "long_range_mode": bool(value & 0x80),
        "low_frequency_mode": bool(value & 0x08),
        "mode": MODE_NAMES[value & 0x07],
    }


def probe(radio: SX127x, reads: int = 5) -> dict:
    """Baca register identitas tanpa menulis apa pun ke radio."""
    versions = [radio.version() for _ in range(reads)]
    stable = len(set(versions)) == 1
    version = versions[0]
    result = {
        "versions": [f"0x{v:02X}" for v in versions],
        "stable": stable,
        "expected": f"0x{EXPECTED_VERSION:02X}",
        "ok": stable and version == EXPECTED_VERSION,
    }
    if result["ok"]:
        result["op_mode"] = decode_op_mode(radio.read_reg(REG_OP_MODE))
        result["frequency_hz"] = round(radio.frequency_hz())
    elif version in (0x00, 0xFF):
        result["hint"] = ("MISO selalu 0x00/0xFF: cek MISO/SCK/NSS, catu 3,3 V "
                          "chip, GND bersama, dan SPI aktif (/dev/spidev0.0).")
    elif not stable:
        result["hint"] = "Nilai berubah-ubah: kabel longgar/terlalu panjang atau GND."
    else:
        result["hint"] = "Chip menjawab tetapi bukan SX127x yang diharapkan."
    return result


def reset_test(radio: SX127x, pulse_reset, test_hz: int = 390_000_000) -> dict:
    """Bukti jalur RESET tanpa memancar: tulis FRF di SLEEP, reset, cek bawaan."""
    radio.write_reg(REG_OP_MODE, MODE_SLEEP | MODE_LOW_FREQ)  # FSK SLEEP
    radio.set_frequency(test_hz)
    before = round(radio.frequency_hz())
    pulse_reset()
    after = round(radio.frequency_hz())
    ok = before == test_hz and after == DEFAULT_FRF_HZ
    out = {"frf_written_hz": before, "frf_after_reset_hz": after,
           "expected_after_reset_hz": DEFAULT_FRF_HZ, "ok": ok}
    if before != test_hz:
        out["hint"] = "Tulis register gagal: cek MOSI."
    elif not ok:
        out["hint"] = "FRF tidak kembali ke bawaan: RESET (D9->GPIO25) tidak sampai."
    return out


class Gpio:
    """RESET (output, aktif rendah) dan DIO0 (input) lewat libgpiod v2."""

    def __init__(self, chip_path: str, reset_gpio: int, dio0_gpio: int):
        import gpiod
        from gpiod.line import Direction, Value
        self._Value = Value
        self.reset_gpio, self.dio0_gpio = reset_gpio, dio0_gpio
        self.req = gpiod.request_lines(chip_path, consumer="als-lora", config={
            reset_gpio: gpiod.LineSettings(direction=Direction.OUTPUT,
                                           output_value=Value.ACTIVE),
            dio0_gpio: gpiod.LineSettings(direction=Direction.INPUT),
        })

    def pulse_reset(self) -> None:
        self.req.set_value(self.reset_gpio, self._Value.INACTIVE)
        time.sleep(0.001)
        self.req.set_value(self.reset_gpio, self._Value.ACTIVE)
        time.sleep(0.010)

    def dio0(self) -> int:
        return 1 if self.req.get_value(self.dio0_gpio) == self._Value.ACTIVE else 0

    def close(self) -> None:
        self.req.release()


def send_and_wait(radio: SX127x, payload: bytes, dio0=None, timeout_s: float = 5.0,
                  clock=time.monotonic, sleep=time.sleep, min_tx_s: float = 0.0) -> dict:
    """Pancarkan satu paket dan tunggu TxDone (polling RegIrqFlags).

    TxDone yang datang lebih cepat dari `min_tx_s` dianggap palsu: sesudah chip ter-reset
    ke FSK, alamat 0x12 adalah RegRxBw sehingga bit TxDone terbaca 1 tanpa pancaran.
    """
    t_start = clock()
    radio.start_tx(payload)
    while True:
        flags = radio.irq_flags()
        if flags & IRQ_TX_DONE:
            t_done = clock()
            level = dio0() if dio0 else None
            radio.clear_irq()
            if t_done - t_start < min_tx_s:
                return {"t_start": t_start, "t_done": None, "tx_done": False,
                        "dio0_at_txdone": level, "fault": "false_txdone"}
            return {"t_start": t_start, "t_done": t_done, "tx_done": True,
                    "dio0_at_txdone": level}
        if clock() - t_start > timeout_s:
            radio.set_mode(MODE_STDBY)
            radio.clear_irq()
            return {"t_start": t_start, "t_done": None, "tx_done": False,
                    "dio0_at_txdone": dio0() if dio0 else None, "fault": "timeout"}
        sleep(0.001)


def _open_spi(bus: int, cs: int, speed_hz: int):
    import spidev
    spi = spidev.SpiDev()
    spi.open(bus, cs)
    spi.max_speed_hz = speed_hz
    spi.mode = 0
    return spi


def cmd_tx(args) -> int:
    if not args.confirm_tx:
        print("Menolak memancar tanpa --confirm-tx (pastikan antena 390 MHz terpasang).",
              file=sys.stderr)
        return 2
    cfg = LoRaConfig(frequency_hz=args.freq, tx_power_dbm=args.power)
    toa = airtime_ms(PACKET_LEN, cfg)
    if args.interval * 1000 < toa:
        print(f"Interval {args.interval}s < time-on-air {toa:.0f} ms", file=sys.stderr)
        return 2
    log_path = Path(args.log or
                    f"logs/lora_tx_{datetime.now():%Y%m%d_%H%M%S}_trial{args.trial}.csv")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    gpio = Gpio(args.gpiochip, args.reset_gpio, args.dio0_gpio)
    spi = _open_spi(args.bus, args.cs, args.speed_hz)
    radio = SX127x(spi)
    try:
        gpio.pulse_reset()
        if radio.version() != EXPECTED_VERSION:
            print("RegVersion bukan 0x12; batal.", file=sys.stderr)
            return 1
        radio.configure(cfg)
        t0 = time.monotonic()
        print(json.dumps({"log": str(log_path), "time_on_air_ms": round(toa, 1),
                          "config": cfg.__dict__}, ensure_ascii=False))
        with open(log_path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["wall_utc", "trial", "seq", "t_ms", "flags", "payload_hex",
                        "tx_done", "tx_ms", "dio0_at_txdone"])
            for seq in range(args.count):
                if seq:
                    next_t = t0 + seq * args.interval
                    time.sleep(max(0.0, next_t - time.monotonic()))
                t_ms = int((time.monotonic() - t0) * 1000)
                pkt = encode_packet(args.trial, seq, t_ms, FLAG_BEACON)
                wall = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                res = send_and_wait(radio, pkt, dio0=gpio.dio0, min_tx_s=0.9 * toa / 1000)
                tx_ms = (round((res["t_done"] - res["t_start"]) * 1000, 1)
                         if res["tx_done"] else "")
                w.writerow([wall, args.trial, seq, t_ms, FLAG_BEACON, pkt.hex(),
                            int(res["tx_done"]), tx_ms, res["dio0_at_txdone"]])
                fh.flush()
                print(f"seq={seq} t_ms={t_ms} tx_done={res['tx_done']} "
                      f"tx_ms={tx_ms} dio0={res['dio0_at_txdone']}", flush=True)
    finally:
        radio.set_mode(MODE_SLEEP)
        spi.close()
        gpio.close()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--bus", type=int, default=0)
        p.add_argument("--cs", type=int, default=0)
        p.add_argument("--speed-hz", type=int, default=1_000_000)
        p.add_argument("--gpiochip", default=DEFAULT_GPIOCHIP)
        p.add_argument("--reset-gpio", type=int, default=DEFAULT_RESET_GPIO)
        p.add_argument("--dio0-gpio", type=int, default=DEFAULT_DIO0_GPIO)

    p = sub.add_parser("probe", help="baca RegVersion/OpMode/frekuensi; tanpa TX")
    common(p)
    p.add_argument("--no-reset", action="store_true",
                   help="lewati pulsa RESET/pembacaan DIO0 (mis. RESET belum disambung)")
    p = sub.add_parser("reset-test", help="bukti jalur RESET; tanpa TX")
    common(p)
    p = sub.add_parser("tx", help="MEMANCAR paket identitas (wajib --confirm-tx)")
    common(p)
    p.add_argument("--trial", type=int, required=True)
    p.add_argument("--count", type=int, default=10)
    p.add_argument("--interval", type=float, default=2.0, help="detik antar paket")
    p.add_argument("--freq", type=int, default=390_000_000)
    p.add_argument("--power", type=int, default=20, help="dBm PA_BOOST 2..20")
    p.add_argument("--log", help="CSV log TX (bawaan logs/lora_tx_*.csv)")
    p.add_argument("--confirm-tx", action="store_true",
                   help="konfirmasi antena terpasang dan izin memancar")
    args = ap.parse_args(argv)

    if args.cmd == "tx":
        return cmd_tx(args)

    out = {"spi": f"/dev/spidev{args.bus}.{args.cs}"}
    if args.cmd == "reset-test":
        gpio = Gpio(args.gpiochip, args.reset_gpio, args.dio0_gpio)
        spi = _open_spi(args.bus, args.cs, args.speed_hz)
        try:
            gpio.pulse_reset()
            out.update(reset_test(SX127x(spi), gpio.pulse_reset))
            gpio.pulse_reset()  # tinggalkan chip pada kondisi bawaan
        finally:
            spi.close()
            gpio.close()
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0 if out["ok"] else 1

    if not args.no_reset:
        gpio = Gpio(args.gpiochip, args.reset_gpio, args.dio0_gpio)
        try:
            gpio.pulse_reset()
            out["reset_gpio"] = args.reset_gpio
            out["dio0_level_after_reset"] = gpio.dio0()
        finally:
            gpio.close()
    spi = _open_spi(args.bus, args.cs, args.speed_hz)
    try:
        out.update(probe(SX127x(spi)))
    finally:
        spi.close()
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
