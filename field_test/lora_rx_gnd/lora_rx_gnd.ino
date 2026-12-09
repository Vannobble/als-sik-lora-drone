/*
 * Penerima LoRa darat (Arduino Uno + Dragino LoRa Shield) untuk uji ALS.
 * Versi 2 (PG-080): RX kontinu + polling DIO0, seperti lora_rx_diag yang
 * terbukti menerima 13/13 paket identik (PG-079).
 *
 * Pasangan pemancar: field_test/lora_sx127x.py di Raspberry Pi (UAV).
 * Profil radio WAJIB sama dengan Pi:
 *   390 MHz, SF10, BW 62,5 kHz, CR 4/5, header eksplisit, CRC radio,
 *   sync word 0x12, preamble 8, LowDataRateOptimize MATI.
 *
 * Library: "LoRa" by Sandeep Mistry 0.8.0. setLdoFlag() memakai pembagian
 * bilangan bulat (1000/(62500/1024) = 16, bukan > 16) sehingga LDRO mati untuk
 * SF10/BW62,5k; Pi menyamakan diri (PG-079, terbukti RegModemConfig3 Uno 0x04).
 *
 * Shield dipasang langsung di atas Uno (NSS D10, RESET D9, DIO0 D2).
 *
 * Keluaran Serial 115200 baud, satu baris CSV per kejadian (kolom pertama = jenis):
 *   BOOT,...                       sekali saat mulai (Uno reset -> muncul lagi)
 *   RX,millis,len,status,trial,seq,gap,t_ms,flags,sik_rssi,sik_remrssi,
 *      sik_noise,sik_remnoise,pkt_rssi,pkt_snr,freq_err_hz,payload_hex
 *        status: OK | BADLEN | BADMAGIC | BADCRC (CRC16 aplikasi)
 *        gap   : jumlah seq yang terlewat sejak paket OK sebelumnya pada trial
 *                yang sama (kosong untuk paket pertama suatu trial)
 *   RXERR,millis                   DIO0 naik tetapi CRC radio salah (paket rusak)
 *   STAT,millis,n_ok,n_bad,n_rxerr,chan_rssi_min,chan_rssi_max
 *        tiap 5 s; RSSI kanal (dBm) sampel tiap 20 ms. Saat tidak ada pancaran
 *        nilainya = noise floor (±-115 dBm di meja, PG-079).
 * millis = jam Uno saat RxDone terdeteksi (pendukung). Waktu terima acuan
 * dicatat oleh logger di laptop saat baris diterima.
 */
#include <SPI.h>
#include <LoRa.h>

#define PIN_SS   10
#define PIN_RST  9
#define PIN_DIO0 2

#define LORA_FREQ    390E6
#define LORA_SF      10
#define LORA_BW      62.5E3
#define LORA_CR_DEN  5      // 4/5
#define LORA_SYNC    0x12
#define LORA_PREAMB  8

// Paket ALS v1 (little-endian), 17 byte -- sama dengan PACKET_FMT di Python.
#define PKT_MAGIC   0xA5
#define PKT_VERSION 1
#define PKT_LEN     17

#define STAT_MS     5000
#define SAMPLE_MS   20

uint8_t buf[64];
uint32_t nOk = 0, nBad = 0, nRxErr = 0;
bool haveLast = false;
uint16_t lastTrial = 0, lastSeq = 0;
int chMin = 0, chMax = -200;
unsigned long lastStat = 0, lastSample = 0;

uint16_t crc16_ccitt(const uint8_t *d, uint8_t n) {
  uint16_t crc = 0xFFFF;
  for (uint8_t i = 0; i < n; i++) {
    crc ^= (uint16_t)d[i] << 8;
    for (uint8_t b = 0; b < 8; b++)
      crc = (crc & 0x8000) ? (crc << 1) ^ 0x1021 : (crc << 1);
  }
  return crc;
}

uint16_t rd16(const uint8_t *p) { return (uint16_t)p[0] | ((uint16_t)p[1] << 8); }
uint32_t rd32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
         ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

void printHex(const uint8_t *d, uint8_t n) {
  for (uint8_t i = 0; i < n; i++) {
    if (d[i] < 0x10) Serial.print('0');
    Serial.print(d[i], HEX);
  }
}

void handlePacket(unsigned long t) {
  uint8_t len = 0;
  while (LoRa.available()) {
    int c = LoRa.read();
    if (len < sizeof(buf)) buf[len++] = (uint8_t)c;
  }
  int rssi = LoRa.packetRssi();
  float snr = LoRa.packetSnr();
  long ferr = LoRa.packetFrequencyError();

  const char *status = "OK";
  if (len != PKT_LEN) status = "BADLEN";
  else if (buf[0] != PKT_MAGIC || buf[1] != PKT_VERSION) status = "BADMAGIC";
  else if (crc16_ccitt(buf, PKT_LEN - 2) != rd16(buf + PKT_LEN - 2)) status = "BADCRC";
  bool ok = (status[0] == 'O');

  Serial.print(F("RX,")); Serial.print(t);
  Serial.print(','); Serial.print(len);
  Serial.print(','); Serial.print(status);
  if (ok) {
    nOk++;
    uint16_t trial = rd16(buf + 2), seq = rd16(buf + 4);
    Serial.print(','); Serial.print(trial);
    Serial.print(','); Serial.print(seq);
    Serial.print(',');
    if (haveLast && trial == lastTrial) Serial.print((uint16_t)(seq - lastSeq - 1));
    haveLast = true; lastTrial = trial; lastSeq = seq;
    Serial.print(','); Serial.print(rd32(buf + 6));   // t_ms
    Serial.print(','); Serial.print(buf[10]);        // flags
    for (uint8_t i = 11; i <= 14; i++) { Serial.print(','); Serial.print(buf[i]); }
  } else {
    nBad++;
    Serial.print(F(",,,,,,,,,"));
  }
  Serial.print(','); Serial.print(rssi);
  Serial.print(','); Serial.print(snr, 1);
  Serial.print(','); Serial.print(ferr);
  Serial.print(','); printHex(buf, len);
  Serial.println();
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_DIO0, INPUT);

  LoRa.setPins(PIN_SS, PIN_RST, PIN_DIO0);
  if (!LoRa.begin(LORA_FREQ)) {
    Serial.println(F("ERR,LoRa.begin gagal (cek shield/jumper)"));
    while (true) {}
  }
  LoRa.setSpreadingFactor(LORA_SF);
  LoRa.setSignalBandwidth(LORA_BW);
  LoRa.setCodingRate4(LORA_CR_DEN);
  LoRa.setSyncWord(LORA_SYNC);
  LoRa.setPreambleLength(LORA_PREAMB);
  LoRa.enableCrc();

  Serial.println(F("BOOT,lora_rx_gnd_v2,390MHz,SF10,BW62.5k,CR4/5,sync0x12,LDRO_off,pkt_v1"));
  Serial.println(F("#RX,millis,len,status,trial,seq,gap,t_ms,flags,sik_rssi,sik_remrssi,"
                   "sik_noise,sik_remnoise,pkt_rssi,pkt_snr,freq_err_hz,payload_hex"));
  Serial.println(F("#RXERR,millis"));
  Serial.println(F("#STAT,millis,n_ok,n_bad,n_rxerr,chan_rssi_min,chan_rssi_max"));

  LoRa.receive();  // RX kontinu, DIO0 = RxDone
  lastStat = lastSample = millis();
}

void loop() {
  if (digitalRead(PIN_DIO0) == HIGH) {
    unsigned long t = millis();
    int n = LoRa.parsePacket();  // > 0 hanya bila RxDone tanpa CRC error radio
    if (n > 0) {
      handlePacket(t);
    } else {
      nRxErr++;
      Serial.print(F("RXERR,")); Serial.println(t);
    }
    LoRa.receive();  // parsePacket meninggalkan mode RX kontinu; masuk lagi
  }

  unsigned long now = millis();
  if (now - lastSample >= SAMPLE_MS) {
    lastSample = now;
    int r = LoRa.rssi();
    if (r < chMin) chMin = r;
    if (r > chMax) chMax = r;
  }
  if (now - lastStat >= STAT_MS) {
    lastStat = now;
    Serial.print(F("STAT,")); Serial.print(now);
    Serial.print(','); Serial.print(nOk);
    Serial.print(','); Serial.print(nBad);
    Serial.print(','); Serial.print(nRxErr);
    Serial.print(','); Serial.print(chMin);
    Serial.print(','); Serial.println(chMax);
    chMin = 0; chMax = -200;
  }
}
