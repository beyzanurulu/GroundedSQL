"""Komut satırından soru sor.

    python -m agent.cli "2017'de geç teslim oranı en yüksek eyalet hangisi?"
    python -m agent.cli --baseline "..."      # düz text-to-SQL
    python -m agent.cli --both "..."          # ikisi yan yana
    python -m agent.cli --json "..."          # ham çıktı
"""
import argparse
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")


def show(out: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
        return
    print(f"\n=== {out['agent']} | {out['status']} | {out['latency_s']} sn | "
          f"{out['usage'].get('total_tokens', 0)} token, {out['usage'].get('llm_calls', 0)} LLM çağrısı ===")
    if out.get("plan"):
        p = {k: v for k, v in out["plan"].items() if v not in (None, [], "")}
        print("plan:", json.dumps(p, ensure_ascii=False))
    if out.get("sql"):
        print("sql:\n  " + out["sql"].replace("\n", "\n  "))
    if out.get("rows"):
        print("sonuç:", out["columns"])
        for r in out["rows"][:10]:
            print("  ", r)
        if len(out["rows"]) > 10:
            print(f"   ... {len(out['rows'])} satır")
    if out.get("error"):
        print("hata:", out["error"].get("message"))
    print("\n" + (out.get("answer") or ""))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("question")
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--both", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--role", default="analyst", help="policies/roles.yml'deki rol")
    args = parser.parse_args()

    if args.baseline or args.both:
        from agent import baseline
        show(baseline.ask(args.question, role=args.role), args.json)
    if not args.baseline or args.both:
        from agent import graph
        show(graph.ask(args.question, role=args.role), args.json)


if __name__ == "__main__":
    main()
