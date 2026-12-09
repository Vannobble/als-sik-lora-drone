"""Uji persamaan, keputusan ALS, dan replay tanpa radio fisik."""

import csv
import io
import json
import math
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
import subprocess
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))
from src.ewma import EwmaJacobson
from src.hard_floor import HardFloor
from src.evaluator import AlsEvaluator
from src.decision import combine_decision
from common import FIELDS, PARAMETERS, radio_values, write_json
from replay import run, load_recording, play_timeline, parameter_sets


class EvaluatorTests(unittest.TestCase):
    def test_threshold_previous_state_and_exact_updates(self):
        engine = EwmaJacobson(.125, .25, 4)
        first = engine.update(100)
        self.assertFalse(first.is_bad)
        second = engine.update(80)
        self.assertTrue(second.is_bad)
        self.assertEqual(second.threshold, 100)
        self.assertEqual(second.estimated_before, 100)
        self.assertEqual(second.estimated, 97.5)
        self.assertEqual(second.deviation, 5)
        third = engine.update(80)
        self.assertEqual(third.threshold, 77.5)
        self.assertFalse(third.is_bad)

    def test_constant_signal_and_full_precision_boundary(self):
        engine = EwmaJacobson(.125, .25, 4)
        for _ in range(20):
            self.assertFalse(engine.update(100).is_bad)
        result = engine.update(99.9999)
        self.assertTrue(result.is_bad)
        self.assertEqual(result.sample, 99.9999)
        self.assertTrue(HardFloor(10).evaluate(10).is_bad)
        self.assertFalse(HardFloor(10).evaluate(10.00001).is_bad)

    def test_invalid_parameters_and_sample_leave_state_unchanged(self):
        for alpha, beta, u in [(0,.25,4),(.1,2,4),(.1,.2,-1),(math.nan,.2,4)]:
            with self.assertRaises(ValueError):
                EwmaJacobson(alpha,beta,u)
        engine = EwmaJacobson(.125,.25,4)
        engine.update(100)
        with self.assertRaises(ValueError):
            engine.update(math.nan)
        self.assertEqual(engine.update(100).threshold,100)

    def test_all_sixteen_patterns_for_three_combinations_no_hf_override(self):
        floors = dict.fromkeys(PARAMETERS,50)
        for pattern in range(16):
            n = pattern.bit_count()
            values = {p:40 if pattern & (1<<i) else 60 for i,p in enumerate(PARAMETERS)}
            for mode, expected in [('OR',n>=1),('AND',n==4),('MAJORITY',n>=3)]:
                with self.subTest(pattern=pattern,mode=mode):
                    engine = AlsEvaluator(mode='B',combination=mode,floors=floors)
                    engine.evaluate(dict.fromkeys(PARAMETERS,100),armed=False)
                    self.assertEqual(engine.evaluate(values).first_trigger,expected)
        with self.assertRaises(ValueError):
            combine_decision({},'AND')

    def test_modes_a_b_c_have_separate_rules(self):
        floors = dict.fromkeys(PARAMETERS,50)
        values = dict.fromkeys(PARAMETERS,90)
        for mode,expected in [('A',True),('B',False),('C',True)]:
            e=AlsEvaluator(mode=mode,floors=floors)
            e.evaluate(dict.fromkeys(PARAMETERS,100),armed=False)
            self.assertEqual(e.evaluate(values).first_trigger,expected)
        with self.assertRaises(ValueError):
            AlsEvaluator(mode='C')

    def test_baseline_latch_recovery_and_new_trial_reset(self):
        floors=dict.fromkeys(PARAMETERS,50)
        e=AlsEvaluator(mode='B',floors=floors)
        low=dict.fromkeys(PARAMETERS,40)
        self.assertFalse(e.evaluate(low,armed=False).first_trigger)
        self.assertFalse(e.evaluate(low,armed=False).latched)
        self.assertTrue(e.evaluate(low).first_trigger)
        self.assertFalse(e.evaluate(dict.fromkeys(PARAMETERS,100)).decision.switch)
        self.assertTrue(e.latched)
        self.assertFalse(e.evaluate(low).first_trigger)
        self.assertFalse(AlsEvaluator(mode='B',floors=floors).latched)

    def test_partial_sample_does_not_mutate_any_estimator(self):
        e=AlsEvaluator()
        e.evaluate(dict.fromkeys(PARAMETERS,100))
        invalid=e.evaluate({'rssi':0})
        self.assertFalse(invalid.valid)
        self.assertIsNone(invalid.decision)
        result=e.evaluate(dict.fromkeys(PARAMETERS,100))
        self.assertTrue(all(v.threshold==100 and not v.is_bad for v in result.ewma.values()))

    def test_parameter_estimators_are_independent(self):
        e=AlsEvaluator()
        e.evaluate(dict.fromkeys(PARAMETERS,100))
        result=e.evaluate({'rssi':50,'remrssi':100,'snr_local':100,'snr_remote':100})
        self.assertTrue(result.ewma['rssi'].is_bad)
        self.assertTrue(all(not result.ewma[p].is_bad for p in PARAMETERS if p!='rssi'))


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def recording(self,name='session',flat=False):
        p=self.root/name;p.mkdir()
        write_json(p/'metadata.json',{'schema_version':1,'config_id':'TEST',
                   'units':{'rssi':'raw','remrssi':'raw','snr_local':'raw_difference','snr_remote':'raw_difference'}})
        write_json(p/'summary.json',{'elapsed_s':12,'error':None})
        mark={'elapsed_s':0,'distance_m':0,'state':'usable','phase':'hold','note':'synthetic fixture'}
        (p/'events.jsonl').write_text(json.dumps(mark)+'\n')
        events=[{'elapsed_s':1,'event':'HEARTBEAT_CONNECTED'},
                {'elapsed_s':5,'effective_elapsed_s':4.9,'event':'HEARTBEAT_LOST'},
                {'elapsed_s':9,'event':'HEARTBEAT_RECOVERED'}]
        (p/'heartbeat_events.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in events))
        with (p/'samples.csv').open('w',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader()
            for t,v in [(0,100),(2,100),(4,50),(7,50),(10,100),(11,50)]:
                if flat:v=100
                row={'elapsed_s':t,'sysid':51,'compid':68,'message_type':'RADIO_STATUS','valid_radio':1,
                     **radio_values({'rssi':v,'remrssi':v,'noise':20,'remnoise':20})}
                writer.writerow(row)
        return p

    def args(self,p,**changes):
        args=Namespace(sessions=[str(p)],outdir=str(self.root/'out'),alpha=.125,beta=.25,u=4,
                       modes=['A'],combinations=['OR'],baseline_seconds=3,floors=None,sweep=False,realtime=False,speed=1)
        for k,v in changes.items():setattr(args,k,v)
        return args

    def test_full_replay_latches_once_keeps_context_and_never_opens_serial(self):
        p=self.recording()
        before=(p/'samples.csv').read_bytes()
        with patch('serial.Serial',side_effect=AssertionError('serial opened')),redirect_stdout(io.StringIO()):
            run(self.args(p))
        report=json.loads((self.root/'out/replay.json').read_text())
        result=report['results'][0]
        self.assertEqual(result['first_trigger_elapsed_s'],4)
        self.assertEqual(result['usable_while_hb_lost_samples'],1)
        self.assertEqual(len((self.root/'out/triggers.jsonl').read_text().splitlines()),1)
        self.assertFalse(report['hardware_output'])
        self.assertEqual(before,(p/'samples.csv').read_bytes())
        with (self.root/'out/decisions.csv').open() as stream:
            trace=list(csv.DictReader(stream))
        self.assertEqual(len(trace),6)
        self.assertEqual(trace[3]['heartbeat_status'],'LOST')
        self.assertEqual(float(trace[2]['rssi_threshold']),100)
        # Sesi berlanjut hingga t=12, tetapi RF terakhir t=11: ekor kosong
        # bukan bukti tersedianya sampel keputusan sesudah baseline 11.5.
        with redirect_stdout(io.StringIO()):
            run(self.args(p,outdir=str(self.root/'tailout'),baseline_seconds=11.5))
        tail=json.loads((self.root/'tailout/replay.json').read_text())['results'][0]
        self.assertFalse(tail['baseline_has_samples_after'])
        self.assertEqual(tail['armed_decisions'],0)

    def test_heartbeat_loss_alone_does_not_trigger(self):
        p=self.recording(flat=True)
        with redirect_stdout(io.StringIO()):run(self.args(p))
        report=json.loads((self.root/'out/replay.json').read_text())
        self.assertIsNone(report['results'][0]['first_trigger_elapsed_s'])

    def test_realtime_preserves_gaps_and_end_without_radio(self):
        now=[0.0];waits=[]
        def sleep(delay):waits.append(delay);now[0]+=delay
        timeline=[(2,1,'radio',{}),(8,0,'heartbeat',{}),(20,2,'end',{})]
        actual=list(play_timeline(timeline,True,2,lambda:now[0],sleep))
        self.assertEqual(actual,timeline)
        self.assertEqual(waits,[1,3,6])

    def test_invalid_raw_skipped_and_legacy_format_supported(self):
        p=self.recording()
        with (p/'samples.csv').open() as stream:
            lines=list(csv.DictReader(stream))
        lines[2]['rssi']='255'
        with (p/'samples.csv').open('w',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=[k for k in FIELDS if k!='valid_radio'],extrasaction='ignore')
            writer.writeheader();writer.writerows(lines)
        r=load_recording(p)
        invalid=[event for event in r['timeline'] if event[2]=='radio' and event[3]['values'] is None]
        self.assertEqual(len(invalid),1)

    def test_sweep_is_ofat_and_state_resets_between_sessions(self):
        p=self.recording();q=self.recording('second')
        self.assertEqual(len(parameter_sets(.125,.25,4,True)),9)
        with redirect_stdout(io.StringIO()):
            run(self.args(p,sessions=[str(p),str(q)],sweep=True,combinations=['OR','AND','MAJORITY']))
        report=json.loads((self.root/'out/replay.json').read_text())
        self.assertEqual(len(report['configs']),27)
        self.assertEqual(len(report['results']),54)
        self.assertTrue(all(r['first_trigger_elapsed_s']==4 for r in report['results']))

    def test_missing_floor_or_mismatched_units_refused_before_output(self):
        p=self.recording()
        with self.assertRaisesRegex(ValueError,'floor|Floor'):
            run(self.args(p,modes=['B']))
        self.assertFalse((self.root/'out').exists())
        floor=self.root/'floor.json'
        write_json(floor,{'config_id':'TEST','units':{'rssi':'dBm'},'floors':dict.fromkeys(PARAMETERS,40)})
        with self.assertRaisesRegex(ValueError,'Satuan'):
            run(self.args(p,modes=['B'],floors=str(floor)))

    def test_output_does_not_overwrite_source_or_existing_result(self):
        p=self.recording()
        with self.assertRaises(ValueError):run(self.args(p,outdir=str(p/'output')))
        with redirect_stdout(io.StringIO()):run(self.args(p))
        with self.assertRaises(FileExistsError):run(self.args(p))

    def test_incomplete_session_cannot_be_replayed(self):
        p=self.recording();(p/'summary.json').unlink()
        with self.assertRaises(FileNotFoundError):load_recording(p)

    def test_full_b_c_replay_with_explicit_candidate_and_wrong_config_refused(self):
        p=self.recording()
        floor=self.root/'floor.json'
        meta=json.loads((p/'metadata.json').read_text())
        write_json(floor,{'config_id':'TEST','units':meta['units'],'status':'synthetic_fixture',
                         'floors':dict.fromkeys(PARAMETERS,60)})
        with redirect_stdout(io.StringIO()):
            run(self.args(p,modes=['B','C'],floors=str(floor)))
        report=json.loads((self.root/'out/replay.json').read_text())
        self.assertEqual([r['first_trigger_elapsed_s'] for r in report['results']],[4,4])
        bad=json.loads(floor.read_text());bad['config_id']='OTHER';write_json(floor,bad)
        with self.assertRaisesRegex(ValueError,'config_id'):
            run(self.args(p,modes=['B'],floors=str(floor),outdir=str(self.root/'other')))

    def test_cli_replay_runs_from_different_working_directory(self):
        p=self.recording()
        process=subprocess.run([sys.executable,str(ROOT.parent/'field_test.py'),'replay',str(p),
                                '--outdir',str(self.root/'cliout'),'--baseline-seconds','3',
                                '--realtime','--speed','1000'],cwd=self.root,
                               capture_output=True,text=True,timeout=20)
        self.assertEqual(process.returncode,0,process.stdout+process.stderr)
        report=json.loads((self.root/'cliout/replay.json').read_text())
        self.assertTrue(report['realtime'])
        self.assertEqual(report['results'][0]['first_trigger_elapsed_s'],4)

    def test_simulator_main_uses_same_evaluator_and_no_dsra(self):
        code = '''
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import main, config
from data_source import LinkSample
class Source:
    def __init__(self):self.samples=iter([100,90,100])
    def get_sample(self):
        try:v=next(self.samples)
        except StopIteration:raise KeyboardInterrupt
        return LinkSample('synthetic','simulator',v,v,20,20)
    def close(self):pass
config.CSV_LOG_DIR=sys.argv[2]
config.BASELINE_SECONDS=0
config.DETECTION_MODE='A'
with patch.object(main,'build_data_source',return_value=Source()),patch.object(main.time,'sleep'):
    main.main()
'''
        process=subprocess.run([sys.executable,'-c',code,str(ROOT.parent/'src'),str(self.root/'simlogs')],
                               cwd=self.root,capture_output=True,text=True,timeout=20)
        self.assertEqual(process.returncode,0,process.stdout+process.stderr)
        log=next((self.root/'simlogs').glob('*.csv'))
        with log.open() as stream:rows=list(csv.DictReader(stream))
        self.assertEqual([r['first_trigger'] for r in rows],['False','True','False'])
        self.assertTrue(all(r['latched']=='True' for r in rows[1:]))


if __name__=='__main__':
    unittest.main()
