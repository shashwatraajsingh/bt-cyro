import argparse
import json
from pathlib import Path

from .integrity import demo
from .irrigation import DEMO, Stage, optimize


def main():
    cli = argparse.ArgumentParser(prog="python -m btcyro", description="BT-CYRO research prototype")
    cmd = cli.add_subparsers(dest="command", required=True)
    for name in ("all", "benchmark", "integrity", "irrigation"):
        sub = cmd.add_parser(name)
        sub.add_argument("--out", type=Path, default=Path("runs"))
        if name in ("all", "benchmark"):
            sub.add_argument("--data", type=Path, default=Path("data/rice.csv"))
        if name in ("all", "irrigation"):
            sub.add_argument("--budget-mm", type=int, default=95)
            sub.add_argument("--scenario", type=Path, help="JSON array of custom Stage records")
    args = cli.parse_args()
    results = {}
    try:
        if args.command in ("all", "benchmark"):
            from .benchmark import run
            results["yield"] = run(args.data)
        if args.command in ("all", "integrity"):
            results["integrity"] = demo()
        if args.command in ("all", "irrigation"):
            stages = DEMO if args.scenario is None else tuple(Stage(**s) for s in json.loads(
                args.scenario.read_text(encoding="utf-8")))
            results["irrigation"] = optimize(stages, args.budget_mm)
        args.out.mkdir(exist_ok=True, parents=True)
        output = args.out / ("bundle.json" if args.command == "all" else args.command + ".json")
        output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(output)
        if args.command == "all":
            from .report import render
            html = args.out / "index.html"
            html.write_text(render(results), encoding="utf-8")
            print(html)
    except (OSError, ValueError, TypeError) as exc:
        cli.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
