import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lora_sx127x as lx  # noqa: E402


class FakeSpi:
    def __init__(self, regs=None, version_seq=None):
        self.regs = dict(regs or {})
        self.version_seq = list(version_seq or [])
        self.writes = []

    def xfer2(self, data):
        addr, value = data[0], data[1]
        if addr & 0x80 and len(data) > 2:
            self.fifo = list(data[1:])
            return [0] * len(data)
        if addr & 0x80:
            self.writes.append((addr & 0x7F, value))
            if addr & 0x7F == lx.REG_IRQ_FLAGS:  # tulis 1 = hapus flag
                self.regs[addr & 0x7F] = self.regs.get(addr & 0x7F, 0) & ~value
            else:
                self.regs[addr & 0x7F] = value
            return [0, 0]
        if addr == lx.REG_VERSION and self.version_seq:
            return [0, self.version_seq.pop(0)]
        return [0, self.regs.get(addr, 0)]


class ProbeTest(unittest.TestCase):
    def test_ok_reads_version_mode_frequency_without_writing(self):
        # Default reset SX1278: FRF 0x6C8000 = 434 MHz, OpMode 0x09 (FSK, LF, STDBY)
        spi = FakeSpi({lx.REG_VERSION: 0x12, lx.REG_OP_MODE: 0x09,
                       lx.REG_FRF_MSB: 0x6C, lx.REG_FRF_MID: 0x80,
                       lx.REG_FRF_LSB: 0x00})
        res = lx.probe(lx.SX127x(spi))
        self.assertTrue(res["ok"])
        self.assertEqual(res["frequency_hz"], 434_000_000)
        self.assertEqual(res["op_mode"]["mode"], "STDBY")
        self.assertFalse(res["op_mode"]["long_range_mode"])
        self.assertEqual(spi.writes, [])

    def test_floating_miso_gives_hint(self):
        res = lx.probe(lx.SX127x(FakeSpi({lx.REG_VERSION: 0xFF})))
        self.assertFalse(res["ok"])
        self.assertIn("MISO", res["hint"])

    def test_unstable_reads_not_ok(self):
        spi = FakeSpi(version_seq=[0x12, 0x12, 0x10, 0x12, 0x12])
        res = lx.probe(lx.SX127x(spi))
        self.assertFalse(res["stable"])
        self.assertFalse(res["ok"])

    def test_register_address_bits(self):
        spi = FakeSpi()
        radio = lx.SX127x(spi)
        radio.write_reg(lx.REG_OP_MODE, 0x80)
        self.assertEqual(spi.writes, [(lx.REG_OP_MODE, 0x80)])
        self.assertEqual(radio.read_reg(lx.REG_OP_MODE), 0x80)


class ConfigTest(unittest.TestCase):
    def test_configure_writes_lora_h_compatible_profile(self):
        spi = FakeSpi()
        lx.SX127x(spi).configure(lx.LoRaConfig())
        r = spi.regs
        # 390 MHz -> FRF 0x618000
        self.assertEqual((r[lx.REG_FRF_MSB], r[lx.REG_FRF_MID], r[lx.REG_FRF_LSB]),
                         (0x61, 0x80, 0x00))
        self.assertEqual(r[lx.REG_MODEM_CONFIG_1], 0x62)  # BW62,5k, CR4/5, eksplisit
        self.assertEqual(r[lx.REG_MODEM_CONFIG_2], 0xA4)  # SF10, CRC on
        self.assertEqual(r[lx.REG_MODEM_CONFIG_3], 0x04)  # AGC, LDRO mati seperti LoRa.h
        self.assertEqual(r[lx.REG_SYNC_WORD], 0x12)
        self.assertEqual(r[lx.REG_PA_CONFIG], 0x8F)       # PA_BOOST 20 dBm
        self.assertEqual(r[lx.REG_PA_DAC], 0x87)
        self.assertEqual(r[lx.REG_DIO_MAPPING_1], 0x40)   # DIO0 = TxDone
        self.assertEqual(r[lx.REG_OP_MODE], 0x89)         # LoRa, LF, STDBY
        # Tidak pernah masuk mode TX saat konfigurasi.
        modes = [v & 0x07 for a, v in spi.writes if a == lx.REG_OP_MODE]
        self.assertNotIn(lx.MODE_TX, modes)
        # LongRange baru diset setelah SLEEP.
        op_writes = [v for a, v in spi.writes if a == lx.REG_OP_MODE]
        self.assertEqual(op_writes[0] & 0x07, lx.MODE_SLEEP)

    def test_airtime_packet_fits_one_second(self):
        toa = lx.airtime_ms(lx.PACKET_LEN, lx.LoRaConfig())
        self.assertAlmostEqual(toa, (8 + 4.25 + 28) * 16.384, places=3)  # LDRO mati
        self.assertLess(toa, 1000)


class PacketTest(unittest.TestCase):
    def test_roundtrip_and_length(self):
        pkt = lx.encode_packet(7, 513, 123456, lx.FLAG_BEACON, (60, 58, 30, 28))
        self.assertEqual(len(pkt), lx.PACKET_LEN)
        self.assertEqual(lx.PACKET_LEN, 17)
        d = lx.decode_packet(pkt)
        self.assertEqual((d["trial"], d["seq"], d["t_ms"], d["flags"]),
                         (7, 513, 123456, lx.FLAG_BEACON))
        self.assertEqual(d["sik_remnoise"], 28)

    def test_crc_rejects_corruption(self):
        pkt = bytearray(lx.encode_packet(1, 2, 3))
        pkt[5] ^= 0x01
        with self.assertRaises(ValueError):
            lx.decode_packet(bytes(pkt))

    def test_crc16_ccitt_reference(self):
        self.assertEqual(lx.crc16_ccitt(b"123456789"), 0x29B1)


class TxTest(unittest.TestCase):
    def test_send_writes_fifo_and_waits_txdone(self):
        spi = FakeSpi()
        radio = lx.SX127x(spi)
        radio.configure(lx.LoRaConfig())
        pkt = lx.encode_packet(1, 0, 0)
        ticks = iter([0.0, 0.1, 0.2, 0.75, 0.75])
        polls = {"n": 0}
        orig = radio.irq_flags

        def irq():
            polls["n"] += 1
            return lx.IRQ_TX_DONE if polls["n"] >= 3 else orig()
        radio.irq_flags = irq
        res = lx.send_and_wait(radio, pkt, dio0=lambda: 1,
                               clock=lambda: next(ticks), sleep=lambda s: None)
        self.assertTrue(res["tx_done"])
        self.assertEqual(res["dio0_at_txdone"], 1)
        self.assertEqual(bytes(spi.fifo), pkt)
        self.assertEqual(spi.regs[lx.REG_PAYLOAD_LENGTH], lx.PACKET_LEN)
        self.assertIn((lx.REG_OP_MODE, 0x8B), spi.writes)  # LoRa, LF, TX

    def test_send_timeout_returns_to_standby(self):
        spi = FakeSpi()
        radio = lx.SX127x(spi)
        t = iter([0.0, 1.0, 6.0])
        res = lx.send_and_wait(radio, b"x", clock=lambda: next(t),
                               sleep=lambda s: None, timeout_s=5.0)
        self.assertFalse(res["tx_done"])
        self.assertEqual(spi.regs[lx.REG_OP_MODE] & 0x07, lx.MODE_STDBY)

    def test_tx_cli_refuses_without_confirm(self):
        rc = lx.main(["tx", "--trial", "1"])
        self.assertEqual(rc, 2)


class ResettableSpi:
    """SX127x tiruan: bit LongRange hanya berubah saat SLEEP; 0x12 = RegRxBw saat FSK."""
    DEFAULT = {lx.REG_VERSION: 0x12, lx.REG_OP_MODE: 0x09, lx.REG_FRF_MSB: 0x6C,
               lx.REG_FRF_MID: 0x80, lx.REG_FRF_LSB: 0x00, 0x12: 0x15}

    def __init__(self):
        self.fsk_tx = 0
        self.reset()

    def reset(self):
        self.regs = dict(self.DEFAULT)

    def xfer2(self, data):
        addr, value = data[0] & 0x7F, data[1]
        lora = bool(self.regs[lx.REG_OP_MODE] & 0x80)
        if not data[0] & 0x80:
            return [0, self.regs.get(addr, 0)]
        if len(data) > 2:
            return [0] * len(data)
        if addr == lx.REG_OP_MODE:
            if self.regs[addr] & 0x07 != lx.MODE_SLEEP:
                value = (value & 0x7F) | (self.regs[addr] & 0x80)
            self.regs[addr] = value
            if value & 0x07 == lx.MODE_TX:
                if value & 0x80:
                    self.regs[0x12] = self.regs.get(0x12, 0) | lx.IRQ_TX_DONE
                else:
                    self.fsk_tx += 1
        elif addr == 0x12:
            self.regs[addr] = (self.regs.get(addr, 0) & ~value) if lora else value & 0x1F
        else:
            self.regs[addr] = value
        return [0, 0]


class ChipResetTest(unittest.TestCase):
    def setUp(self):
        self.spi = ResettableSpi()
        self.radio = lx.SX127x(self.spi)
        self.cfg = lx.LoRaConfig()
        self.radio.configure(self.cfg)

    def test_lora_active_detects_reset(self):
        self.assertTrue(self.radio.lora_active(self.cfg.frequency_hz))
        self.spi.reset()
        self.assertFalse(self.radio.lora_active(self.cfg.frequency_hz))

    def test_reset_chip_gives_false_txdone_that_is_rejected(self):
        self.spi.reset()
        t = iter([0.0, 0.001] * 2)
        old = lx.send_and_wait(self.radio, b"x" * 17, clock=lambda: next(t))
        self.assertTrue(old["tx_done"])  # perilaku lama: seolah terkirim dalam 1 ms
        res = lx.send_and_wait(self.radio, b"x" * 17, clock=lambda: next(t), min_tx_s=0.59)
        self.assertFalse(res["tx_done"])
        self.assertEqual(res["fault"], "false_txdone")

    def test_normal_duration_accepted(self):
        t = iter([0.0, 0.66])
        res = lx.send_and_wait(self.radio, b"x" * 17, clock=lambda: next(t), min_tx_s=0.59)
        self.assertTrue(res["tx_done"])


class ResetTest(unittest.TestCase):
    def test_reset_restores_default_frequency(self):
        spi = FakeSpi()

        def pulse():
            spi.regs.update({lx.REG_FRF_MSB: 0x6C, lx.REG_FRF_MID: 0x80,
                             lx.REG_FRF_LSB: 0x00})
        res = lx.reset_test(lx.SX127x(spi), pulse)
        self.assertTrue(res["ok"])
        self.assertEqual(res["frf_written_hz"], 390_000_000)

    def test_reset_line_not_connected(self):
        res = lx.reset_test(lx.SX127x(FakeSpi()), lambda: None)
        self.assertFalse(res["ok"])
        self.assertIn("RESET", res["hint"])


if __name__ == "__main__":
    unittest.main()
