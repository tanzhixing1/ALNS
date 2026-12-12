"""Run the selected speed-first E-Layer configuration. SA remains enabled."""
import argparse
import json
from layer_v2 import run

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path')
    parser.add_argument('--seed', type=int, default=7)
    parser.add_argument('--rounds', type=int, default=20)
    parser.add_argument('--calibrated', action='store_true',
                        help='Use 5/60 waiting fee on pre-calibrated paper inputs')
    print(json.dumps(run(arm='no_sa', **vars(parser.parse_args())), indent=2))
