"""Command line entry point: python -m vtf <command>."""
import argparse
import os
import sys

from . import __version__
from .concept import demo

STAGES = [
    (1, "Concept and setup", "done"),
    (2, "Data and chart generator", "done"),
    (3, "Scene generator", "done"),
    (4, "Questions, answer keys, skills and probes", "done"),
    (5, "Independent verifier", "done"),
    (6, "Fairness filters and blind controls", "done"),
    (7, "Variation, difficulty, twins, traps, adaptive", "done"),
    (8, "Solver ladder, scoring, error classification", "done"),
    (9, "Real-model run", "done"),
    (10, "Break-point analysis", "todo"),
    (11, "Report and repeatability proof", "todo"),
    (12, "README, demo and packaging", "todo"),
]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="vtf", description="Visual Task Factory")
    sub = p.add_subparsers(dest="cmd")
    d = sub.add_parser("demo", help="show the seed -> data -> answer idea")
    d.add_argument("--seed", type=int, default=42)
    c = sub.add_parser("charts", help="generate sample chart images")
    c.add_argument("--seed", type=int, default=42)
    c.add_argument("--per-kind", type=int, default=2)
    c.add_argument("--out", default="out/charts")
    b = sub.add_parser("build", help="generate, verify and gate a full task set")
    b.add_argument("--seed", type=int, default=42)
    b.add_argument("--per-kind", type=int, default=24)
    b.add_argument("--scenes", type=int, default=30)
    b.add_argument("--out", default="out/tasks")
    b.add_argument("--no-report", action="store_true")
    e = sub.add_parser("ladder", help="difficulty ladder, solver ladder, twins, break-points")
    e.add_argument("--seed", type=int, default=42)
    e.add_argument("--per-level", type=int, default=2)
    e.add_argument("--steps", type=int, default=24)
    e.add_argument("--out", default="out/stage78")
    e.add_argument("--model", action="append", default=[],
                   help="vision model to evaluate, e.g. openai/gpt-4o "
                        "(repeat for several)")
    e.add_argument("--model-limit", type=int, default=None,
                   help="cap how many tasks each model is asked, spread "
                        "evenly across the difficulty levels")
    e.add_argument("--base-url", default=None,
                   help="OpenAI-compatible endpoint; needed for Gemini or Groq")
    e.add_argument("--reasoning-effort", default=None,
                   help="none|low|medium|high for thinking models; 'none' is "
                        "much faster and these answers need no reasoning")
    e.add_argument("--rpm", type=int, default=None,
                   help="pace requests per minute, to stay inside a free tier")
    g = sub.add_parser("ping", help="send ONE image to a model to check the setup")
    g.add_argument("--model", default="gemini-2.5-flash")
    g.add_argument("--base-url", default=None)
    g.add_argument("--reasoning-effort", default=None)
    g.add_argument("--raw", action="store_true",
                   help="print the exact request URL and the full error body")
    g.add_argument("--list", action="store_true",
                   help="list the model ids this key can reach, and exit")
    sub.add_parser("status", help="show which stages are built")
    sub.add_parser("version", help="print version")
    args = p.parse_args(argv)

    if args.cmd == "demo":
        print(demo(args.seed))
    elif args.cmd == "charts":
        from .render import generate_all  # imported here so other commands stay fast
        recs = generate_all(args.seed, args.per_kind, args.out)
        from .gallery import build_gallery
        page = os.path.join(args.out, "gallery.html")
        build_gallery(args.out, page)
        print(f"wrote {len(recs)} charts and {page}")
    elif args.cmd == "build":
        from .pipeline import build
        r = build(args.seed, args.per_kind, args.scenes, args.out)
        print(f"sources {r['sources']}, verified {r['sources_verified']}")
        print(f"candidate tasks {r['candidate_tasks']} -> kept {r['kept_tasks']}")
        for k, v in r["funnel"].items():
            print(f"   {k:<28} {v}")
        if not args.no_report:
            from .report import build_report
            print("report:", build_report(args.out, os.path.join(args.out, "report.html")))
    elif args.cmd == "ladder":
        from .stage78 import run
        p = run(args.seed, args.out, args.per_level, args.steps,
                models=args.model, model_limit=args.model_limit,
                base_url=args.base_url, rpm=args.rpm,
                reasoning_effort=args.reasoning_effort)
        for r in p["results"]:
            b = r["break_points"]
            bp = b.get("break_point_level")
            print(f"  {r['solver']:<14} accuracy {r['accuracy']:.1%}"
                  f"   break-point {'level ' + str(bp) if bp else 'none'}")
        for name, st in (p.get("models") or {}).items():
            print(f"  {name}: {st['api_calls']} calls, {st['cache_hits']} cached, "
                  f"${st['cost_usd']}, {st['error_count']} errors")
        from .report78 import build_eval_report
        print("report:", build_eval_report(args.out, os.path.join(args.out, "report.html")))
    elif args.cmd == "ping":
        from .llm import list_models, ping
        if args.list:
            try:
                for m in list_models(base_url=args.base_url):
                    print(" ", m)
            except Exception as exc:
                print("could not list models:", type(exc).__name__, exc)
                return 1
            return 0
        if args.raw:
            from .llm import DEFAULT_BASE
            base = (args.base_url or os.environ.get("VTF_BASE_URL")
                    or DEFAULT_BASE).rstrip("/")
            print(f"  POST {base}/chat/completions")
            print(f"  model {args.model!r}")
        try:
            r = ping(args.model, base_url=args.base_url,
                     reasoning_effort=args.reasoning_effort)
        except Exception as exc:
            print("FAILED before sending:", type(exc).__name__, exc)
            return 1
        print(f"  endpoint   {r['base_url']}")
        print(f"  model      {r['model']}")
        print(f"  question   {r['question']}")
        print(f"  expected   {r['expected']}")
        print(f"  raw reply  {r['raw_reply']!r}")
        print(f"  parsed     {r['parsed']}")
        print(f"  correct    {r['correct']}   ({r['ms']} ms)")
        if r["stats"]["error_count"]:
            for e in r["stats"]["errors"]:
                print("  error      " + e)
            return 1
        print("  image      " + r["image"])
    elif args.cmd == "status":
        for n, name, state in STAGES:
            print(f"[{'x' if state == 'done' else ' '}] stage {n:>2}  {name}")
    elif args.cmd == "version":
        print(__version__)
    else:
        p.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
