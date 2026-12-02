"""Run Steps 2-6 on extracted facts.

  python3 resolve_cli.py samples/go_digit_satp.json
  python3 resolve_cli.py samples/reliance_comprehensive.json --json
"""
import argparse
import json

from raterkit import resolve


def comp_text(name, c):
    a = c.get("applicability")
    if a == "not_applicable":
        return [f"  {name}: NOT APPLICABLE  ({c['reason']})"]
    if a == "not_published":
        return [f"  {name}: NOT PUBLISHED   ({c['reason']})"]
    if c["status"] == "resolved":
        out = [f"  {name}: {c['percent']:g}%"]
        if c.get("collapsed_unknowns"):
            out.append(f"      (unknowns that did not change the rate: {', '.join(c['collapsed_unknowns'])})")
        return out
    if c["status"] == "ambiguous":
        out = [f"  {name}: AMBIGUOUS - {c.get('reason')}"]
        for r in c["conditional_rates"]:
            cond = ", ".join(f"{k} = {v}" for k, v in r["if"].items()) or "as read"
            out.append(f"      if {cond}: {r['percent']:g}%")
        if c.get("collapsed_unknowns"):
            out.append(f"      (did not change the rate: {', '.join(c['collapsed_unknowns'])})")
        return out
    return [f"  {name}: UNSUPPORTED - {c.get('reason')}"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("facts", help="JSON file with the extracted policy facts")
    p.add_argument("--json", action="store_true", help="print the full result JSON")
    a = p.parse_args()
    r = resolve(json.load(open(a.facts)))
    if a.json:
        print(json.dumps(r, indent=2, ensure_ascii=False))
        return
    print(f"STATUS: {r['status'].upper()}    insurer: {r['insurer']}")
    if r.get("reason"):
        print(f"REASON: {r['reason']}")
    if r.get("missing_facts"):
        print(f"MISSING FACTS: {', '.join(r['missing_facts'])}")
    for name in ("od", "tp"):
        if name in r.get("rates", {}):
            print("\n".join(comp_text(name.upper(), r["rates"][name])))
    print(f"CONFIDENCE: {r['confidence']['level']} - {r['confidence']['reason']}")
    for w in r["warnings"]:
        print(f"WARNING: {w}")
    print("\nTRACE:")
    for t in r["trace"]:
        print("  " + t)
    print("\nCITATIONS:")
    for c in r["citations"]:
        print("  " + json.dumps(c, ensure_ascii=False))


if __name__ == "__main__":
    main()
