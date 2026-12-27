"""CPU cost and retained model count for a repeated schedule/verify loop."""
from argparse import ArgumentParser
import gc
from pathlib import Path
import resource
import sys
from time import perf_counter
from unittest.mock import patch
from weakref import WeakSet

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import import_sass
from assembler.sass_latencies import LatencyModel
from experiments.sm120_schedule.benchmark import TUNED


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--rounds', type=int, nargs='+', default=[5, 100, 250, 500])
    args = parser.parse_args()
    if min(args.rounds) < 1:
        parser.error('rounds must be positive')
    f = import_sass('IMAD R3, R1, R2, R3; '*3 +
                    'ISETP.LT.U32.AND P0,PT,R3,R4,PT; @P0 EXIT; EXIT;')
    original = LatencyModel.with_raw_gap_rules
    live = WeakSet()

    def tracked(self, *args, **kwargs):
        model = original(self, *args, **kwargs)
        live.add(model)
        return model

    print('calls\tprofile\tms_per_call\tlive_models\tpeak_rss_KiB_linux')
    with patch.object(LatencyModel, 'with_raw_gap_rules', tracked):
        for n in args.rounds:
            for label, rules in [('none', None), ('tuned', TUNED)]:
                gc.collect()
                start = perf_counter()
                for _ in range(n):
                    trial = f.schedule(cfg_scoreboards='grouped', reuse='balanced',
                                       latency_profile=rules)
                    trial.verify_schedule(latency_profile=rules)
                elapsed = perf_counter() - start
                gc.collect()
                print(n, label, f'{elapsed*1000/n:.3f}', len(live),
                      resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, sep='\t')


if __name__ == '__main__':
    main()
