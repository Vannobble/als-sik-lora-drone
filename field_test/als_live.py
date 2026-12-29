"""ALS live di recorder: konfigurasi terkunci (PARAM-OPS-001/HF-OPS-002) + pemancar LoRa.

Pembagian:
    load_locked_config  baca parameter_als_v2.json, cek SHA-256 Hard Floor, config_id
    LiveAls             logika murni; trigger pertama identik dengan replay validasi
    LoRaBeacon          thread pemancar (beacon sejak awal / diam sampai trigger)
    AlsLive             pendengar SessionWriter: menulis als_live.jsonl dan lora_tx.csv

Aturan warm-up live (EVAL-PROT-001, sama dengan validation_v2_final/evaluate.py):
blok dekat = sampel RF valid sejak HEARTBEAT_CONNECTED pertama sampai mark move
pertama; N baru diketahui saat mark move, sehingga saat itu dihitung base = sampel
ke-floor(N/2). Bila keputusan BAD (ready) sudah terjadi di [base, move), trigger
LOGIS memakai waktu itu (FP_NORMAL) dan aksi fisik baru bisa dilakukan saat move
(ditandai retro). EWMA tidak bergantung pada armed, jadi state identik dengan replay.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.evaluator import AlsEvaluator, PARAMETERS  # noqa: E402
from src.decision import combine_decision, evaluate_parameter  # noqa: E402

import lora_sx127x as lx  # noqa: E402

FLAG_RETRO = 0x04  # trigger logis terjadi sebelum move (FP_NORMAL), dipancarkan saat move
MAX_TX_RETRIES = 1
LORA_MODES = ("off", "beacon", "trigger")
TX_FIELDS = ("wall_epoch", "trial", "seq", "flags", "t_ms", "tx_start_elapsed_s",
             "tx_done_elapsed_s", "tx_ms", "tx_done", "dio0_at_txdone",
             "sik_rssi", "sik_remrssi", "sik_noise", "sik_remnoise",
             "trigger_logical_elapsed_s", "trigger_decision_elapsed_s", "payload_hex",
             "tx_attempts")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_locked_config(param_path, name, config_id):
    """Kembalikan (kwargs AlsEvaluator, manifest). Menolak bila input terkunci berubah."""
    param_path = Path(param_path).resolve()
    params = json.loads(param_path.read_text(encoding="utf-8"))
    if params.get("config_id") != config_id:
        raise ValueError(f"config_id parameter {params.get('config_id')} != rekaman {config_id}")
    if name not in params["configurations"]:
        raise ValueError(f"Konfigurasi {name} tidak ada di {param_path.name}")
    cfg = params["configurations"][name]
    floors = None
    manifest = {"parameters": {"file": str(param_path), "version": params.get("version"),
                               "sha256": sha256(param_path)}, "config": name}
    if cfg["mode"] in ("B", "C"):
        hf = params["hard_floor"]
        hf_path = (ROOT / hf["file"]).resolve()
        digest = sha256(hf_path)
        if digest != hf["sha256"]:
            raise ValueError(f"SHA-256 {hf_path.name} berubah dari yang dikunci {params.get('version')}")
        hf_data = json.loads(hf_path.read_text(encoding="utf-8"))
        if hf_data.get("config_id") != config_id:
            raise ValueError("config_id Hard Floor berbeda dari rekaman")
        floors = {p: float(v) for p, v in hf_data["floors"].items()}
        manifest["hard_floor"] = {"file": str(hf_path), "version": hf_data.get("version"),
                                  "sha256": digest, "floors": floors}
    kwargs = {"alpha": cfg.get("alpha", 0.125), "beta": cfg.get("beta", 0.25),
              "u": cfg.get("u", 4.0), "mode": cfg["mode"], "combination": cfg["combination"],
              "floors": floors}
    manifest["evaluator"] = kwargs
    return kwargs, manifest


def trigger_cause(result, combination):
    """Rincian penyebab keputusan SWITCH (hanya pencatatan; tidak mengubah keputusan).

    Per indikator: nilai, ambang EWMA, floor, dan BAD oleh EWMA/HF menurut mode evaluator.
    `penyebab`: kombinasi diulang dengan EWMA saja dan HF saja --
    EWMA (hanya EWMA cukup), HARD_FLOOR (hanya HF cukup), EWMA_DAN_HF (masing-masing cukup),
    GABUNGAN (perlu campuran EWMA dan HF antar indikator). None bila hasil tidak lengkap.
    """
    params = getattr(result, "parameters", None)
    ewma = getattr(result, "ewma", None)
    if not getattr(result, "valid", False) or not params or not ewma:
        return None
    hf = getattr(result, "hard_floor", {}) or {}
    indicators = {}
    for p in PARAMETERS:
        st, e = params[p], ewma[p]
        by = "+".join(n for n, bad in (("EWMA", st.ewma_bad), ("HF", st.hard_floor_bad)) if bad)
        indicators[p] = {"value": e.sample, "ewma_threshold": round(e.threshold, 2),
                         "floor": hf[p].floor if p in hf else None,
                         "ewma_bad": bool(st.ewma_bad), "hf_bad": bool(st.hard_floor_bad),
                         "bad_oleh": by or None}
    only = {}
    for name, pick in (("ewma", lambda st: (st.ewma_bad, False)), ("hf", lambda st: (False, st.hard_floor_bad))):
        only[name] = combine_decision({p: evaluate_parameter(p, *pick(params[p])) for p in PARAMETERS},
                                      combination).switch
    if only["ewma"] and only["hf"]:
        cause = "EWMA_DAN_HF"
    elif only["ewma"]:
        cause = "EWMA"
    elif only["hf"]:
        cause = "HARD_FLOOR"
    else:
        cause = "GABUNGAN"
    return {"penyebab": cause, "ewma_saja_cukup": only["ewma"], "hf_saja_cukup": only["hf"],
            "indikator": indicators}


def format_cause(cause):
    if not cause:
        return "penyebab: tidak tersedia"
    parts = [f"{p}={c['value']:.0f}({c['bad_oleh'] or 'GOOD'})" for p, c in cause["indikator"].items()]
    return f"penyebab: {cause['penyebab']} | " + " ".join(parts)


class LiveAls:
    """Trigger pertama live; tidak tahu apa pun tentang serial/LoRa/berkas."""

    def __init__(self, evaluator):
        self.engine = evaluator
        self.connected_at = None
        self.move_at = None
        self.base = None
        self.warmup_n = None
        self.near = []  # (elapsed, bad_and_ready) sampel valid blok dekat
        self.trigger = None
        self.trigger_cause = None
        self._near_causes = {}  # elapsed -> rincian penyebab untuk sampel blok dekat yang SWITCH
        self.samples = 0
        self.last = None

    def on_heartbeat(self, event):
        if event.get("event") == "HEARTBEAT_CONNECTED" and self.connected_at is None:
            self.connected_at = float(event["elapsed_s"])

    def on_move(self, elapsed):
        """Mark move pertama; kembalikan dict trigger retro bila ada, selain itu None."""
        if self.move_at is not None:
            return None
        self.move_at = float(elapsed)
        near = [(t, bad) for t, bad in self.near if t < self.move_at]
        self.warmup_n = len(near)
        self.base = near[len(near) // 2][0] if near else self.move_at
        retro = next((t for t, bad in near if t >= self.base and bad), None)
        if retro is not None and self.trigger is None:
            self.engine.latched = True
            self.trigger = {"logical_elapsed_s": retro, "retro": True}
            self.trigger_cause = self._near_causes.get(retro)
            return self.trigger
        return None

    def on_sample(self, elapsed, values):
        """values = dict 4 indikator atau None (invalid). Kembalikan (Evaluation, trigger|None)."""
        self.samples += 1
        result = self.engine.evaluate(values or {}, armed=self.move_at is not None)
        self.last = result
        if (result.valid and self.move_at is None and self.connected_at is not None
                and elapsed >= self.connected_at):
            bad = bool(result.ready and result.decision.switch)
            self.near.append((float(elapsed), bad))
            if bad:
                self._near_causes[float(elapsed)] = trigger_cause(result, self._combination())
        if result.first_trigger and self.trigger is None:
            self.trigger = {"logical_elapsed_s": float(elapsed), "retro": False}
            self.trigger_cause = trigger_cause(result, self._combination())
            return result, self.trigger
        return result, None

    def _combination(self):
        return getattr(self.engine, "combination", "AND")

    def status(self):
        if self.trigger:
            text = f"TRIGGER t={self.trigger['logical_elapsed_s']:.2f}s" + (" (retro)" if self.trigger["retro"] else "")
            if self.trigger_cause:
                text += f" oleh {self.trigger_cause['penyebab']}"
            return text
        if self.move_at is None:
            return "warm-up/blok dekat (belum mark move)"
        return f"armed sejak move t={self.move_at:.1f}s (base {self.base:.1f}s, N={self.warmup_n})"


class LoRaBeacon:
    """Thread pemancar. send(payload) -> dict hasil seperti lx.send_and_wait."""

    def __init__(self, send, mode, trial, interval, elapsed, on_sent, recover=None,
                 on_recovery=None):
        if mode not in ("beacon", "trigger"):
            raise ValueError("mode LoRa harus beacon/trigger")
        self.send, self.mode, self.trial = send, mode, trial
        self.interval, self.elapsed, self.on_sent = float(interval), elapsed, on_sent
        self.recover = recover
        self.on_recovery = on_recovery or (lambda info: None)
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._sik = (lx.SIK_INVALID,) * 4
        self._trigger = None
        self._trigger_pending = False
        self.sent = 0
        self.error = None
        self.thread = threading.Thread(target=self._run, name="lora-tx", daemon=True)

    def start(self):
        self.thread.start()

    def set_sik(self, raw):
        with self._lock:
            self._sik = tuple(int(v) & 0xFF for v in raw)

    def trigger(self, info):
        with self._lock:
            if self._trigger is None:
                self._trigger = dict(info)
                self._trigger_pending = True
        self._wake.set()

    def stop(self, timeout=5.0):
        self._stop.set()
        self._wake.set()
        if self.thread.is_alive():
            self.thread.join(timeout)

    def _run(self):
        try:
            next_t = self.elapsed() if self.mode == "beacon" else None
            while not self._stop.is_set():
                with self._lock:
                    trig, pending = self._trigger, self._trigger_pending
                if trig is None and self.mode == "trigger":
                    self._wake.wait(0.5)
                    self._wake.clear()
                    continue
                now = self.elapsed()
                if not pending and next_t is not None and now < next_t:
                    self._wake.wait(next_t - now)
                    self._wake.clear()
                    continue
                with self._lock:
                    sik = self._sik
                    first = self._trigger_pending
                    self._trigger_pending = False
                flags = (lx.FLAG_BEACON if self.mode == "beacon" else 0)
                if trig is not None:
                    flags |= lx.FLAG_ALS_TRIGGER | (FLAG_RETRO if trig.get("retro") else 0)
                t_start = self._send_one(flags, sik, trig if first else None)
                # Paket berikutnya satu interval sesudah awal paket ini; tidak menumpuk bila tertinggal.
                next_t = max(t_start + self.interval, self.elapsed())
        except Exception as exc:  # dicatat; recorder SiK tetap berjalan
            self.error = repr(exc)

    def _send_one(self, flags, sik, first_trig=None):
        """Kirim satu paket; bila pancaran tidak sah, pulihkan radio lalu ulangi sekali."""
        attempt = 0
        while True:
            attempt += 1
            t_start = self.elapsed()
            payload = lx.encode_packet(self.trial, self.sent, int(t_start * 1000), flags, sik)
            res = self.send(payload)
            if res.get("tx_done") or self.recover is None or attempt > MAX_TX_RETRIES:
                break
            error = None
            try:
                self.recover()
            except Exception as exc:  # radio belum menjawab; dicoba lagi pada paket berikutnya
                error = repr(exc)
            self.on_recovery({"seq": self.sent, "fault": res.get("fault"),
                              "ok": error is None, "error": error})
            if error is not None:
                break
        t_done = self.elapsed()
        self.on_sent({"wall_epoch": time.time(), "trial": self.trial, "seq": self.sent,
                      "flags": flags, "t_ms": int(t_start * 1000),
                      "tx_start_elapsed_s": t_start,
                      "tx_done_elapsed_s": t_done if res.get("tx_done") else "",
                      "tx_ms": round((res["t_done"] - res["t_start"]) * 1000, 1) if res.get("tx_done") else "",
                      "tx_done": int(bool(res.get("tx_done"))),
                      "dio0_at_txdone": res.get("dio0_at_txdone"),
                      "sik_rssi": sik[0], "sik_remrssi": sik[1],
                      "sik_noise": sik[2], "sik_remnoise": sik[3],
                      "trigger_logical_elapsed_s": first_trig["logical_elapsed_s"] if first_trig else "",
                      "trigger_decision_elapsed_s": first_trig.get("decision_elapsed_s", "") if first_trig else "",
                      "payload_hex": payload.hex(), "tx_attempts": attempt})
        self.sent += 1
        return t_start

    def calibrate(self, count, interval=None):
        """Sesudah stop(): kirim `count` paket FLAG_CAL berurutan (sinkron, di thread pemanggil).

        Seq melanjutkan paket uji sehingga (trial, seq) tetap unik; jam t_ms sama dengan sesi.
        Mengembalikan jumlah paket terkirim; galat dicatat di self.error.
        """
        if self.thread.is_alive():
            raise RuntimeError("calibrate() hanya sesudah stop()")
        interval = self.interval if interval is None else float(interval)
        with self._lock:
            sik = self._sik
        n = 0
        try:
            for i in range(int(count)):
                if i:
                    time.sleep(max(0.0, t_start + interval - self.elapsed()))
                t_start = self._send_one(lx.FLAG_CAL, sik)
                n += 1
        except Exception as exc:
            self.error = repr(exc)
        return n


class AlsLive:
    """Pendengar SessionWriter. Membuka/menutup berkas sendiri di direktori sesi."""

    def __init__(self, directory, evaluator_kwargs, manifest, elapsed, lora=None, cal_count=0):
        self.directory = Path(directory)
        self.live = LiveAls(AlsEvaluator(**evaluator_kwargs))
        self.manifest = manifest
        self.elapsed = elapsed
        self.lora = lora  # LoRaBeacon atau None
        self.cal_count = int(cal_count) if lora is not None else 0
        self.cal_sent = 0
        self.events = (self.directory / "als_live.jsonl").open("x", encoding="utf-8")
        self._events_lock = threading.Lock()
        self._marks_offset = 0
        self._marks_buf = ""
        self.tx_file = self.tx_csv = None
        if lora is not None:
            self.tx_file = (self.directory / "lora_tx.csv").open("x", newline="", encoding="utf-8")
            self.tx_csv = csv.DictWriter(self.tx_file, fieldnames=TX_FIELDS)
            self.tx_csv.writeheader()
            self.tx_file.flush()
        self.log("START", manifest=manifest,
                 lora_mode=lora.mode if lora else "off",
                 lora_trial=lora.trial if lora else None,
                 lora_interval_s=lora.interval if lora else None,
                 lora_cal_count=self.cal_count)

    def log(self, event, **data):
        record = {"event": event, "elapsed_s": self.elapsed(), "epoch": time.time(), **data}
        with self._events_lock:
            self.events.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            self.events.flush()

    def on_tx(self, row):
        self.tx_csv.writerow(row)
        self.tx_file.flush()
        if row["trigger_logical_elapsed_s"] != "":
            self.log("LORA_FIRST_TRIGGER_TX", seq=row["seq"], tx_start_elapsed_s=row["tx_start_elapsed_s"],
                     tx_done_elapsed_s=row["tx_done_elapsed_s"], flags=row["flags"],
                     tx_done=row["tx_done"], tx_attempts=row["tx_attempts"])

    def on_recovery(self, info):
        self.log("LORA_RECOVERY", **info)
        print(f"[LORA] pancaran seq {info['seq']} tidak sah ({info['fault']}); "
              + ("radio diatur ulang" if info["ok"] else f"pemulihan gagal: {info['error']}"),
              flush=True)

    def _fire(self, trig, values):
        trig["decision_elapsed_s"] = self.elapsed()
        self.log("ALS_TRIGGER", logical_elapsed_s=trig["logical_elapsed_s"], retro=trig["retro"],
                 decision_elapsed_s=trig["decision_elapsed_s"], values=values,
                 config=self.manifest["config"], cause=self.live.trigger_cause)
        print(f"[ALS TRIGGER {self.manifest['config']}] t={trig['logical_elapsed_s']:.2f}s"
              + (" (retro: sebelum move, FP_NORMAL)" if trig["retro"] else ""), flush=True)
        print(f"  {format_cause(self.live.trigger_cause)}", flush=True)
        if self.lora is not None:
            self.lora.trigger(trig)

    # --- dipanggil SessionWriter ---
    def on_heartbeat(self, event):
        self.live.on_heartbeat(event)

    def on_radio(self, elapsed, values, raw):
        if self.lora is not None:
            self.lora.set_sik(raw.get(k, lx.SIK_INVALID) for k in ("rssi", "remrssi", "noise", "remnoise"))
        _, trig = self.live.on_sample(elapsed, {p: values[p] for p in PARAMETERS} if values else None)
        if trig is not None:
            self._fire(trig, {p: values[p] for p in PARAMETERS} if values else None)

    # --- dipanggil loop recorder ---
    def poll_marks(self):
        """Baca baris baru events.jsonl (ditulis mark.py); hanya baris lengkap."""
        path = self.directory / "events.jsonl"
        try:
            with path.open(encoding="utf-8") as stream:
                stream.seek(self._marks_offset)
                chunk = stream.read()
                self._marks_offset = stream.tell()
        except FileNotFoundError:
            return
        self._marks_buf += chunk
        *lines, self._marks_buf = self._marks_buf.split("\n")
        for line in lines:
            if not line.strip():
                continue
            mark = json.loads(line)
            if mark.get("phase") != "move" or mark.get("retrospective") or self.live.move_at is not None:
                continue
            trig = self.live.on_move(mark["elapsed_s"])
            self.log("ARMED", move_elapsed_s=self.live.move_at, base_elapsed_s=self.live.base,
                     warmup_n=self.live.warmup_n, connected_elapsed_s=self.live.connected_at)
            print(f"[ALS] armed: move t={self.live.move_at:.1f}s, warm-up N={self.live.warmup_n}, "
                  f"base={self.live.base:.1f}s", flush=True)
            if trig is not None:
                self._fire(trig, None)

    def status_line(self):
        text = f"  ALS {self.manifest['config']}: {self.live.status()}"
        if self.lora is not None:
            text += f" | LoRa {self.lora.mode} trial={self.lora.trial} terkirim={self.lora.sent}"
            if self.lora.error:
                text += f" ERROR={self.lora.error}"
        return text

    def close(self):
        if self.lora is not None:
            self.lora.stop()
            if self.cal_count and self.lora.error is None and not self.lora.thread.is_alive():
                # K3 (PG-085): kalibrasi jam di 0 m agar sinkron Pi-laptop ada walau ALS tidak memicu
                self.log("LORA_CAL_START", count=self.cal_count, seq_first=self.lora.sent)
                self.cal_sent = self.lora.calibrate(self.cal_count)
                self.log("LORA_CAL_END", sent=self.cal_sent, error=self.lora.error)
        self.log("STOP", samples=self.live.samples, trigger=self.live.trigger,
                 trigger_cause=self.live.trigger_cause,
                 move_elapsed_s=self.live.move_at, base_elapsed_s=self.live.base,
                 warmup_n=self.live.warmup_n,
                 lora_sent=self.lora.sent if self.lora else None,
                 lora_cal_sent=self.cal_sent,
                 lora_error=self.lora.error if self.lora else None)
        self.events.close()
        if self.tx_file is not None:
            self.tx_file.close()


class LoRaHardware:
    """Buka GPIO/SPI, reset, cek 0x12, configure. Dipakai recorder sebelum sesi dibuat."""

    def __init__(self, power_dbm=20, bus=0, cs=0, speed_hz=1_000_000,
                 gpiochip=lx.DEFAULT_GPIOCHIP, reset_gpio=lx.DEFAULT_RESET_GPIO,
                 dio0_gpio=lx.DEFAULT_DIO0_GPIO):
        self.cfg = lx.LoRaConfig(tx_power_dbm=power_dbm)
        self.gpio = lx.Gpio(gpiochip, reset_gpio, dio0_gpio)
        try:
            self.spi = lx._open_spi(bus, cs, speed_hz)
        except Exception:
            self.gpio.close()
            raise
        self.radio = lx.SX127x(self.spi)
        try:
            self.recover()
        except Exception:
            self.close()
            raise

    def recover(self):
        """Reset chip, cek identitas, dan tulis ulang profil radio. Tidak memancar."""
        self.gpio.pulse_reset()
        version = self.radio.version()
        if version != lx.EXPECTED_VERSION:
            raise OSError(f"LoRa RegVersion 0x{version:02X}, bukan 0x12; cek wiring/catu")
        self.radio.configure(self.cfg)
        if not self.radio.lora_active(self.cfg.frequency_hz):
            raise OSError("LoRa tidak masuk mode LoRa sesudah dikonfigurasi")

    def send(self, payload):
        if not self.radio.lora_active(self.cfg.frequency_hz):
            return {"tx_done": False, "t_start": None, "t_done": None,
                    "dio0_at_txdone": None, "fault": "radio_reset"}
        toa_s = lx.airtime_ms(len(payload), self.cfg) / 1000
        return lx.send_and_wait(self.radio, payload, dio0=self.gpio.dio0,
                                timeout_s=2 * toa_s, min_tx_s=0.9 * toa_s)

    def describe(self):
        return {"config": self.cfg.__dict__,
                "time_on_air_ms": round(lx.airtime_ms(lx.PACKET_LEN, self.cfg), 1),
                "low_data_rate_optimize": self.cfg.low_data_rate_optimize}

    def close(self):
        try:
            self.radio.set_mode(lx.MODE_SLEEP)
        except Exception:
            pass
        self.spi.close()
        self.gpio.close()
