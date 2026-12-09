"""Contoh hitung switching latency trial 242 dengan lora_sync (berkas masukan hanya dibaca)."""
import json, sys
sys.path.insert(0, '/home/raspi/skripsi/field_test')
import lora_sync as ls
RX = '/home/raspi/skripsi/logs/uji_gedung_20261129/rx_uji2_runtestesTESputuslewatgedungffix3.csv'
SES = '/home/raspi/skripsi/field_test/data/20261129_214413_474622/'
_, _, trials = ls.analyze(RX, SES + 'lora_tx.csv')
summ, pk = trials[242]
dec = [json.loads(l) for l in open(SES + 'als_live.jsonl') if 'ALS_TRIGGER' in l][0]['decision_elapsed_s']
first = min((p for p in pk if p['flags'] & 0x02), key=lambda p: p['seq'])
out = dict(toa_s=summ['toa_s'], offset_s=summ['offset_s'], drift_ppm=summ['drift_ppm'], n=summ['n'], n_used=summ['n_used'],
           resid_med_ms=summ['resid_abs_median_ms'], seq=first['seq'], flags=first['flags'], t_tx=first['t_tx_pi_s'],
           h_rx=first['host_wall_epoch'], t_rx_pi=first['t_rx_pi_s'], t_decision=dec,
           latency_ms=(first['t_rx_pi_s'] - dec) * 1000, mismatch=summ.get('payload_mismatch'))
print(json.dumps(out, indent=1))
json.dump(out, open('/home/raspi/skripsi/field_test/results/contoh_hitung_20261201/latency242.json', 'w'), indent=1)
