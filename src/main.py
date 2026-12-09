"""Demo pipeline ALS. Untuk rekaman radio gunakan field_test.py; evaluasi log: replay.

Sumber → validasi/SNR → evaluator EWMA/Hard Floor → kombinasi → latch logis → CSV.
Tidak mengaktifkan LoRa. DSRA tidak dipakai; simulator memakai interval tetap.
Adapter MAVLink lama hanya untuk diagnosis, belum menggantikan recorder pasif.
"""

import time

import config
from data_source import DataSource, SimulatedDataSource
from evaluator import AlsEvaluator, PARAMETERS
from logger import CsvLogger
from signal_processor import compute_snr


def build_data_source() -> DataSource:
    if config.DATA_SOURCE == "simulator":
        return SimulatedDataSource(config.SIMULATOR_SCENARIO, seed=config.SIMULATOR_SEED)
    if config.DATA_SOURCE == "mavlink":
        from mavlink_reader import MavlinkReader
        return MavlinkReader(config.SERIAL_PORT, config.BAUDRATE, config.HEARTBEAT_TIMEOUT)
    raise ValueError(f"DATA_SOURCE tidak dikenal: {config.DATA_SOURCE!r}")


def main():
    # Floor debug tidak boleh diam-diam dibawa ke adapter radio aktual.
    if config.DATA_SOURCE != "simulator" and config.DETECTION_MODE in ("B", "C"):
        raise ValueError("Gunakan replay dengan berkas floor eksplisit untuk mode B/C pada data aktual")
    floors = dict(zip(PARAMETERS, (config.HARD_FLOOR_RSSI, config.HARD_FLOOR_REMRSSI,
                                  config.HARD_FLOOR_SNR_LOCAL, config.HARD_FLOOR_SNR_REMOTE)))
    engine = AlsEvaluator(config.EWMA_ALPHA, config.EWMA_BETA, config.EWMA_U,
                          config.DETECTION_MODE, config.COMBINATION_MODE,
                          floors if config.DETECTION_MODE in ("B", "C") else None)
    source = build_data_source()
    logger = CsvLogger(config.CSV_LOG_DIR)
    started = time.monotonic()
    last_print = float("-inf")
    print("Evaluator logis; tidak ada output GPIO/LoRa. Baseline:", config.BASELINE_SECONDS, "detik")
    try:
        while True:
            link = source.get_sample()
            try:
                processed = compute_snr(link)
            except ValueError as exc:
                print("Sampel tidak dipakai evaluator:", exc)
                continue
            values = {"rssi": link.rssi, "remrssi": link.remrssi,
                      "snr_local": processed.snr_local, "snr_remote": processed.snr_remote}
            elapsed = time.monotonic() - started
            result = engine.evaluate(values, armed=elapsed >= config.BASELINE_SECONDS)
            row = {"timestamp": link.timestamp, "latitude": link.latitude, "longitude": link.longitude,
                   "altitude": link.altitude, "noise": link.noise, "remnoise": link.remnoise, **values,
                   "combination_mode": config.COMBINATION_MODE, "detection_mode": config.DETECTION_MODE,
                   "final_decision": result.decision.link_status_str, "switch": result.decision.switch_str,
                   "first_trigger": result.first_trigger, "latched": result.latched, "armed": result.armed,
                   "sampling_interval_ms": config.BASE_SAMPLING_INTERVAL_S * 1000
                   if config.DATA_SOURCE == "simulator" else ""}
            for key in PARAMETERS:
                row["ewma_" + key] = result.ewma[key].estimated
                row["threshold_" + key] = result.ewma[key].threshold
                row["hardfloor_" + key] = ("BAD" if result.hard_floor[key].is_bad else "GOOD") if key in result.hard_floor else "N/A"
                row["decision_" + key] = result.parameters[key].status_str
            logger.write_row(row)
            if elapsed - last_print >= config.TERMINAL_REFRESH_INTERVAL_S:
                print(f"t={elapsed:.1f}s mode={config.DETECTION_MODE}/{config.COMBINATION_MODE} "
                      f"armed={result.armed} keputusan={result.decision.link_status_str} "
                      f"trigger_pertama={result.first_trigger} latch_logis={result.latched}")
                for key in PARAMETERS:
                    e = result.ewma[key]
                    print(f"  {key}: sampel={e.sample:.3f} threshold_sebelumnya={e.threshold:.3f} "
                          f"estimasi_baru={e.estimated:.3f}")
                last_print = elapsed
            if config.DATA_SOURCE == "simulator":
                time.sleep(config.BASE_SAMPLING_INTERVAL_S)
    except KeyboardInterrupt:
        print("\nDemo dihentikan.")
    finally:
        logger.close()
        source.close()


if __name__ == "__main__":
    main()
