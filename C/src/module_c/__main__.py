"""Public CLI specified in INTERFACE_CONTRACT.md."""
import argparse
import sys
from pathlib import Path
from uuid import uuid4

from .identity import run_identity
from .io import ContextPackage, Handoff, new_package, read_json
from .pipeline import Analysis
from .validation import validate


def parser():
    cli = argparse.ArgumentParser(prog="module_c")
    subcommands = cli.add_subparsers(dest="command", required=True)
    for name in ("run", "tool", "resume", "validate"):
        command = subcommands.add_parser(name)
        command.add_argument("--a-handoff", type=Path, required=True)
        if name != "tool":
            command.add_argument("--b-package", type=Path, required=True)
        if name == "validate":
            command.add_argument("--package", type=Path, required=True)
        else:
            command.add_argument("--config", type=Path, required=True)
            command.add_argument("--out", type=Path, required=True)
            command.add_argument("--offline", action="store_true")
        if name == "resume":
            command.add_argument("--previous-package", type=Path, required=True)
            command.add_argument("--tool-results", type=Path, required=True)
        if name == "tool":
            command.add_argument("--request", type=Path, required=True)
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        handoff = Handoff(args.a_handoff)
        if args.command != "tool":
            b = ContextPackage(args.b_package, handoff)
        if args.command == "validate":
            validate(args.package, handoff, b)
            print("module_c: validated")
            return 0
        config = read_json(args.config)
        run_id = "c_" + uuid4().hex
        with new_package(args.out) as root:
            if args.command == "tool":
                status = run_identity(root, handoff, args.request, args.config, config, args.offline, run_id)
            else:
                analysis = Analysis(root, handoff, b, args.config, config, args.offline, run_id)
                if args.command == "resume":
                    analysis.restore(args.previous_package)
                    analysis.accept_results(args.tool_results)
                analysis.process()
                status = analysis.write(getattr(args, "tool_results", None))
                validate(root, handoff, b)
        print(f"module_c: {run_id} {'partial' if status == 2 else 'completed'}")
        return status
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"module_c: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
