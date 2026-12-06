"""./eval <command>   Tests the agent in the folder above (..). The agent never reads this folder.

run --set dev|heldout [--runs 3] [--yes] [--max-usd N] [--resume DIR] [--allow-api-billing]
        run the agent on a test set with planted bugs, score it against the answer key and compare with the
        reference agent (paid with --yes; without it only the estimate is printed)
score <results dir>
        recompute a scorecard after you rule the pending claims (free)
frontend --recordings <folder> --truth <file>
        test frame picking and local masking on your recordings against the screens you picked by hand (free)
"""
import argparse, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'scorer')); sys.path.insert(0, os.path.join(HERE, 'frontend'))


def main():
    ap = argparse.ArgumentParser(prog='./eval', formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest='cmd')
    s = sub.add_parser('run'); s.add_argument('--set', choices=['dev', 'heldout'], default='dev'); s.add_argument('--runs', type=int, default=3)
    s.add_argument('--yes', action='store_true'); s.add_argument('--max-usd', type=float); s.add_argument('--resume')
    s.add_argument('--allow-api-billing', action='store_true')
    s = sub.add_parser('score'); s.add_argument('eval_dir')
    s = sub.add_parser('frontend'); s.add_argument('--recordings', required=True); s.add_argument('--truth', required=True)
    a = ap.parse_args()
    if a.cmd == 'run':
        import evaluate; return evaluate.main(a)
    if a.cmd == 'score':
        import evaluate; return evaluate.rescore(a.eval_dir)
    if a.cmd == 'frontend':
        import test; return test.main(a.recordings, a.truth)
    ap.print_help(); return 0


if __name__ == '__main__':
    sys.exit(main() or 0)
