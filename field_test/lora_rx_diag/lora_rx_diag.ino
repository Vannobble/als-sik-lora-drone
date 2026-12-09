/*
 * DIAGNOSIS penerima LoRa (Arduino Uno + Dragino LoRa Shield).
 * Bukan logger uji; dipakai saat lora_rx_gnd tidak menerima paket.
 *
 * 1) Mencetak register SX127x Uno (bandingkan dengan Pi):
 *      0x06-0x08 = 61 80 00 (390 MHz)   0x1D = 62 (BW62,5k CR4/5)
 *      0x1E = A4 (SF10, CRC)             0x26 = 4  (AGC, LDRO mati seperti LoRa.h)
 *      0x39 = 12 (sync word)
 * 2) Mode RX kontinu; tiap 1 s mencetak "RSSI,millis,min,max" (dBm kanal 390 MHz).
 *    Saat Pi memancar (742 ms tiap 2 s) max harus naik jauh di atas noise (mis. -110 -> -40).
 *      max naik tapi tidak ada PKT  -> energi sampai, parameter/frekuensi tidak cocok
 *      max tidak naik               -> RF tidak sampai (antena, versi shield, PA/catu Pi)
 * 3) "PKT,..." = paket diterima; "RXERR" = DIO0 naik tetapi CRC salah.
 */
#include <SPI.h>
#include <LoRa.h>

#define PIN_SS   10
#define PIN_RST  9
#define PIN_DIO0 2

uint8_t buf[64];
int rmin = 0, rmax = -200;
unsigned long lastPrint = 0, lastSample = 0;

void setup() {
  Serial.begin(115200);
  pinMode(PIN_DIO0, INPUT);
  LoRa.setPins(PIN_SS, PIN_RST, PIN_DIO0);
  if (!LoRa.begin(390E6)) {
    Serial.println(F("ERR,LoRa.begin gagal (RegVersion bukan 0x12: cek shield/jumper)"));
    while (true) {}
  }
  LoRa.setSpreadingFactor(10);
  LoRa.setSignalBandwidth(62.5E3);
  LoRa.setCodingRate4(5);
  LoRa.setSyncWord(0x12);
  LoRa.setPreambleLength(8);
  LoRa.enableCrc();

  Serial.println(F("REGDUMP"));
  LoRa.dumpRegisters(Serial);
  Serial.println(F("DIAG_READY,390MHz,SF10,BW62.5k,CR4/5,sync0x12"));
  LoRa.receive();  // RX kontinu, DIO0 = RxDone
  rmin = 0; rmax = -200;
}

void loop() {
  unsigned long now = millis();

  if (digitalRead(PIN_DIO0) == HIGH) {
    int n = LoRa.parsePacket();  // RxDone tanpa CRC error -> n > 0
    if (n > 0) {
      uint8_t len = 0;
      while (LoRa.available()) {
        int c = LoRa.read();
        if (len < sizeof(buf)) buf[len++] = (uint8_t)c;
      }
      Serial.print(F("PKT,")); Serial.print(now);
      Serial.print(','); Serial.print(len);
      Serial.print(','); Serial.print(LoRa.packetRssi());
      Serial.print(','); Serial.print(LoRa.packetSnr(), 1);
      Serial.print(','); Serial.print(LoRa.packetFrequencyError());
      Serial.print(',');
      for (uint8_t i = 0; i < len; i++) {
        if (buf[i] < 0x10) Serial.print('0');
        Serial.print(buf[i], HEX);
      }
      Serial.println();
    } else {
      Serial.print(F("RXERR,")); Serial.println(now);
    }
    LoRa.receive();  // kembali ke RX kontinu
  }

  if (now - lastSample >= 20) {
    lastSample = now;
    int r = LoRa.rssi();
    if (r < rmin) rmin = r;
    if (r > rmax) rmax = r;
  }
  if (now - lastPrint >= 1000) {
    lastPrint = now;
    Serial.print(F("RSSI,")); Serial.print(now);
    Serial.print(','); Serial.print(rmin);
    Serial.print(','); Serial.println(rmax);
    rmin = 0; rmax = -200;
  }
}
