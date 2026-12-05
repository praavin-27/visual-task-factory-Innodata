"""Print the model findings from a finished ladder run.

    python findings.py [out/stage78]

Everything here is read from stage78.json, which the run itself wrote.
"""
import json
import ospython findings.py
import sys

d = sys.argv[1] if len(sys.argv) > 1 else "out/stage78"
p = json.load(open(os.path.join(d, "stage78.json"), encoding="utf-8"))

models = [r for r in p["results"] if r["solver"].startswith("model:")]
if not models:
    sys.exit("No model in this run. Re-run with --model <name>.")
pixel = next((r for r in p["results"] if r["solver"] == "pixel"), None)
blind = next((r for r in p["results"] if r["solver"] == "blind_text"), None)

for m in models:
    name = m["solver"]
    print("=" * 66)
    print(f"{name}   overall {m['accuracy']:.1%} on {m['n']} tasks")
    if blind:
        print(f"  beats the best blind solver by "
              f"{(m['accuracy'] - blind['accuracy']) * 100:.1f} points")
    print()

    print("ACCURACY BY SKILL" + (" (model vs pixel)" if pixel else ""))
    for skill in sorted(m["by_skill"]):
        a = m["by_skill"][skill]["accuracy"]
        n = m["by_skill"][skill]["n"]
        row = f"  {skill:<18} {a:>6.0%}  (n={n})"
        if pixel and skill in pixel["by_skill"]:
            b = pixel["by_skill"][skill]["accuracy"]
            if b is not None and a is not None:
                row += f"   pixel {b:>5.0%}   {'model' if a > b else 'pixel'} ahead"
        print(row)
    print()

    print("ACCURACY BY DIFFICULTY LEVEL")
    bp = m["break_points"]
    for lv in sorted(m["by_level"], key=lambda k: int(k)):
        acc = m["by_level"][lv]["accuracy"]
        n = m["by_level"][lv]["n"]
        mark = "  <-- breaks here" if str(bp.get("break_point_level")) == str(lv) else ""
        bar = "#" * int(round((acc or 0) * 30))
        print(f"  level {lv}  {acc:>6.0%} (n={n:>3})  {bar}{mark}")
    print(f"  started at {bp['start_accuracy']:.0%}, floor {bp['floor']:.0%}, "
          f"fell {bp['drop']:.0%} overall")
    print()

    print("FAILURE TYPES")
    for e in m["errors"].values():
        print(f"  {e['label']:<34} {e['count']:>4}  {e['share']:>4.0%}   "
              f"worst on {e['worst_template']}")
    print()

    if m.get("recurring_weaknesses"):
        print("RECURRING WEAKNESSES")
        for w in m["recurring_weaknesses"][:6]:
            print(f"  {w['template']:<24} wrong {w['error_rate']:.0%} of "
                  f"{w['attempts']}   usually {w['usual_failure'].lower()}")
        print()

    t = p["twins"].get(name)
    if t:
        print(f"TWINS  both halves right on {t['both_correct']} of {t['pairs']} "
              f"pairs ({t['consistency']:.0%})")
        print(f"  one half only: {t['one_correct']}   neither: {t['neither_correct']}")
    a = p["adaptive"].get(name)
    if a:
        print(f"ADAPTIVE  threshold level {a['threshold_level']} "
              f"({a['threshold_difficulty']})")
        print("  path  " + "".join("^" if s["correct"] else "v" for s in a["path"]))
    print(f"API  {m['api_stats']['api_calls']} calls, "
          f"{m['api_stats']['cache_hits']} cached, "
          f"{m['api_stats']['error_count']} errors")

print("=" * 66)
print("twin consistency, every solver:",
      {k: f"{v['consistency']:.0%}" for k, v in p["twins"].items()})
