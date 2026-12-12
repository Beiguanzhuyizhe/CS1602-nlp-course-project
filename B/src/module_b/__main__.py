import argparse
import json
import sys
from .core import run, reextract
from .tools import execute_tool
from .validation import validate


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='command', required=True)
    for name in ('run','validate','tool','reextract'):
        s = sub.add_parser(name)
        s.add_argument('--a-handoff', required=True)
        if name!='run':
            s.add_argument('--package', required=True)
        if name=='run':
            s.add_argument('--config', required=True)
        if name!='validate':
            s.add_argument('--out', required=True)
            s.add_argument('--offline', action='store_true')
        if name=='tool':
            s.add_argument('--request', required=True)
    args = p.parse_args()
    try:
        if args.command=='validate':
            errors = validate(args.a_handoff, args.package)
            print(json.dumps({'valid':not errors, 'errors':errors}, ensure_ascii=False))
            return 1 if errors else 0
        if args.command=='run':
            return run(args.a_handoff, args.config, args.out, args.offline)
        if args.command=='reextract':
            return reextract(args.a_handoff, args.package, args.out)
        return execute_tool(args.request, args.a_handoff, args.package, args.out, args.offline)
    except (ValueError, OSError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__=='__main__':
    sys.exit(main())
