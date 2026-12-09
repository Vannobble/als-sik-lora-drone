"""Acuan komunikasi GCS→UAV; timer ini tidak memicu switching RF/LoRa."""

import json
import math

from common import stats

MAV_TYPE_GCS = 6
MAV_AUTOPILOT_INVALID = 8


class HeartbeatMonitor:
    def __init__(self, source=(255, 190), timeout_s=5.0, duplicate_window_s=0.25):
        if not math.isfinite(timeout_s) or timeout_s <= 0:
            raise ValueError("Timeout heartbeat harus finite > 0")
        if not math.isfinite(duplicate_window_s) or not 0 <= duplicate_window_s < timeout_s:
            raise ValueError("Jendela duplikasi harus >=0 dan lebih pendek dari timeout")
        self.source = source
        self.timeout_s = timeout_s
        self.duplicate_window_s = duplicate_window_s
        self.status = "WAITING"
        self.first = self.last = None
        self.matched = self.accepted = self.duplicates = self.ignored = 0
        self.losses = self.recoveries = 0
        self.gaps = []
        self._recent = {}

    def advance(self, elapsed):
        """Dipanggil setiap iterasi, bahkan saat serial kosong/statistik RF berlanjut."""
        if (self.last is not None and self.status != "LOST"
                and elapsed - self.last >= self.timeout_s):
            self.status = "LOST"
            self.losses += 1
            deadline = self.last + self.timeout_s
            return [{"event": "HEARTBEAT_LOST", "elapsed_s": elapsed,
                     "effective_elapsed_s": deadline, "timeout_s": self.timeout_s,
                     "last_heartbeat_elapsed_s": self.last,
                     "observed_delay_s": max(0.0, elapsed - deadline),
                     "loss_episode": self.losses, "source": self.source}]
        return []

    def observe(self, source, sequence, data, elapsed):
        # Periksa batas dahulu: pesan yang kembali sesudah 5 s tidak menghapus LOST.
        events = self.advance(elapsed)
        if (data.get("type") != MAV_TYPE_GCS
                or data.get("autopilot") != MAV_AUTOPILOT_INVALID or source[0] == 0):
            reason = "not_valid_gcs_identity"
        elif self.source is not None and source != self.source:
            reason = "different_gcs_source"
        else:
            reason = None
        if reason:
            self.ignored += 1
            return {"matched": False, "accepted": False, "duplicate": False,
                    "reason": reason, "interval_s": None, "events": events}
        self.matched += 1
        if self.source is None:
            self.source = source
        fingerprint = (source, sequence, json.dumps(data, sort_keys=True, default=str))
        self._recent = {key: stamp for key, stamp in self._recent.items()
                        if elapsed - stamp <= self.duplicate_window_s}
        if self.duplicate_window_s > 0 and fingerprint in self._recent:
            self.duplicates += 1
            return {"matched": True, "accepted": False, "duplicate": True,
                    "reason": "same_sequence_payload_in_short_window", "interval_s": None,
                    "events": events}
        self._recent[fingerprint] = elapsed
        # Memori terbatas walaupun pengirim bermasalah membanjiri pesan.
        if len(self._recent) > 512:
            self._recent.pop(next(iter(self._recent)))
        interval = elapsed - self.last if self.last is not None else None
        if interval is not None:
            self.gaps.append(interval)
        if self.last is None:
            self.first = elapsed
            events.append({"event": "HEARTBEAT_CONNECTED", "elapsed_s": elapsed,
                           "effective_elapsed_s": elapsed, "source": self.source})
        elif self.status == "LOST":
            self.recoveries += 1
            events.append({"event": "HEARTBEAT_RECOVERED", "elapsed_s": elapsed,
                           "effective_elapsed_s": elapsed, "source": self.source,
                           "loss_episode": self.losses, "heartbeat_gap_s": interval,
                           "outage_after_timeout_s": elapsed - (self.last + self.timeout_s)})
        self.last = elapsed
        self.accepted += 1
        self.status = "CONNECTED"
        return {"matched": True, "accepted": True, "duplicate": False,
                "reason": "accepted", "interval_s": interval, "events": events}

    def snapshot(self, elapsed):
        return {"status": self.status, "source": self.source, "timeout_s": self.timeout_s,
                "duplicate_window_s": self.duplicate_window_s,
                "age_s": elapsed - self.last if self.last is not None else None,
                "first_heartbeat_elapsed_s": self.first, "last_heartbeat_elapsed_s": self.last,
                "matched_messages": self.matched, "accepted_messages": self.accepted,
                "duplicate_messages": self.duplicates, "ignored_messages": self.ignored,
                "loss_episodes": self.losses, "recoveries": self.recoveries,
                "gap_stats_s": stats(self.gaps),
                "active_outage_after_timeout_s": max(0.0, elapsed - self.last - self.timeout_s)
                if self.last is not None and self.status == "LOST" else None}
