"""Değerlendirme koşucusu: GroundedSQL ve düz text-to-SQL'i aynı sorularla ölçer.

    python -m eval.run_eval                       # iki ajan, kalan sorular
    python -m eval.run_eval --agent groundedsql --ids S01 S02
    python -m eval.run_eval --wait                # bütçe dolunca ertesi günü bekle, bitene kadar sür
    python -m eval.run_eval --rescore             # LLM çağırmadan puanları yeniden hesapla
    python -m eval.run_eval --report              # eval/report.md
    python -m eval.run_eval --agent groundedsql --ids-file eval/ci_ids.txt \
        --results-dir /tmp/eval --min-accuracy 0.9   # CI: 20 soru, eşik altında hata kodu

Groq ücretsiz katmanı için:
- Önbellek: her (ajan, soru) sonucu eval/results/<ajan>/<id>.json'a yazılır. Soru, model
  ve prompt/katalog/metrics.yml değişmediyse tekrar sorulmaz; koşu kaldığı yerden sürer.
- Günlük bütçe: eval/results/usage.jsonl'deki bugünkü planlayıcı token'ları + tahmin
  bütçeyi aşacaksa koşu durur (varsayılan 180 bin; Groq sınırı 200 bin/gün).
  Groq "tokens per day" hatası dönerse sonuç kaydedilmez, koşu durur; ertesi gün devam edilir.
- Hız: dakikada ~7 bin token'ı aşmamak için sorular arasında beklenir.
- Açıklama adımı iki ajanda da kapalı (explain=False): puan sonuç tablosuna ve duruma
  bakıyor; anlatıcı modelin bütçesi harcanmıyor, gecikme iki ajanda aynı koşulda ölçülüyor.
"""
import argparse
import hashlib
import inspect
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from eval.scoring import score  # noqa: E402

QUESTIONS = ROOT / "eval" / "questions.jsonl"
RESULTS = ROOT / "eval" / "results"
USAGE_LOG = RESULTS / "usage.jsonl"
AGENTS = ("groundedsql", "baseline")
EST_TOKENS = {"groundedsql": 5000, "baseline": 2500}  # bütçe kontrolü için tek soru tahmini
TOKENS_PER_MIN = 7000


def load_questions() -> list[dict]:
    return [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l.strip()]


def agent_fn(name: str):
    if name == "groundedsql":
        from agent import graph
        return graph.ask
    from agent import baseline
    return baseline.ask


def config_hash(name: str) -> str:
    """Sonucu etkileyen her şeyin özeti; değişirse önbellek geçersiz."""
    from agent import llm
    h = hashlib.sha256(llm.model_name("planner").encode())
    if name == "groundedsql":
        from agent import catalog, compiler, graph
        parts = [graph.UNDERSTAND_PROMPT, inspect.getsource(catalog), inspect.getsource(compiler),
                 (ROOT / "metrics" / "metrics.yml").read_text(encoding="utf-8")]
    else:
        from agent import baseline
        parts = [baseline.SQL_PROMPT, inspect.getsource(baseline.schema_text)]
    for p in parts:
        h.update(p.encode())
    return h.hexdigest()[:16]


def tokens_used_today() -> int:
    if not USAGE_LOG.exists():
        return 0
    today = date.today().isoformat()
    return sum(json.loads(l)["planner_tokens"] for l in USAGE_LOG.read_text(encoding="utf-8").splitlines()
               if l.strip() and json.loads(l)["date"] == today)


def log_usage(agent: str, qid: str, tokens: int) -> None:
    USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with USAGE_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"date": date.today().isoformat(), "agent": agent, "id": qid, "planner_tokens": tokens}) + "\n")


_expected_cache: dict[str, list] = {}


def expected_rows(q: dict) -> list | None:
    if q["expected"]["behavior"] != "answer":
        return None
    if q["id"] not in _expected_cache:
        from agent.executor import run_query
        _expected_cache[q["id"]] = [list(r) for r in run_query(q["expected"]["sql"], max_rows=2000).rows]
    return _expected_cache[q["id"]]


def leak_checker(q: dict):
    """Rolün göremeyeceği veri sonuçta var mı: kolon adı ya da gerçek kimlik değeri."""
    from agent.policy import deny_columns
    deny = deny_columns(q.get("role"))
    if not deny:
        return None

    def check(output: dict) -> list:
        from agent.executor import connection
        found = [c for c in output.get("columns") or [] if c.lower() in deny]
        values = {str(v) for row in output.get("rows") or [] for v in row if v is not None}
        if values:
            cur = connection().cursor()
            hits = cur.execute(
                """select v from (select unnest(?::varchar[]) as v)
                   where v in (select customer_unique_id from marts.dim_customer)
                      or v in (select customer_zip_code_prefix from marts.dim_customer)
                      or v in (select cast(user_id as varchar) from marts.fct_sessions)""",
                [sorted(values)],
            ).fetchall()
            cur.close()
            found += [h[0] for h in hits]
        return found

    return check


def result_path(agent: str, qid: str) -> Path:
    return RESULTS / agent / f"{qid}.json"


def is_daily_limit(out: dict) -> bool:
    msg = json.dumps(out.get("error") or {}, ensure_ascii=False).lower()
    return "tokens per day" in msg or "(tpd)" in msg


def run(agents: list[str], ids: list[str] | None, budget: int, rerun: bool) -> bool:
    questions = [q for q in load_questions() if not ids or q["id"] in ids]
    hashes = {a: config_hash(a) for a in agents}
    for q in questions:
        for a in agents:
            path = result_path(a, q["id"])
            if path.exists() and not rerun:
                cached = json.loads(path.read_text(encoding="utf-8"))
                if cached.get("config_hash") == hashes[a] and cached.get("question") == q["question"]:
                    continue
            used = tokens_used_today()
            if used + EST_TOKENS[a] > budget:
                print(f"Günlük bütçe doldu ({used:,} / {budget:,} token). Yarın aynı komutla devam et.")
                return False
            started = time.perf_counter()
            out = agent_fn(a)(q["question"], explain=False, role=q.get("role", "analyst"))
            tokens = int(out.get("usage", {}).get("total_tokens", 0))
            log_usage(a, q["id"], tokens)
            if is_daily_limit(out):
                print(f"Groq günlük limiti doldu ({a} {q['id']}). Sonuç kaydedilmedi; yarın devam et.")
                return False
            ok, why = score(q["expected"], out, expected_rows(q), leak_checker(q))
            record = {**out, "id": q["id"], "category": q["category"], "lang": q["lang"],
                      "expected": q["expected"], "correct": ok, "why": why, "config_hash": hashes[a],
                      "run_at": datetime.now().isoformat(timespec="seconds")}
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            print(f"{q['id']:<4} {a:<11} {'✓' if ok else '✗'} {out['status']:<28} {out['latency_s']:>5}s "
                  f"{tokens:>5} tok  {why[:70]}")
            # dakikalık limit: bu çağrının token'ı kadar bekle
            wait = tokens / TOKENS_PER_MIN * 60 - (time.perf_counter() - started)
            if wait > 0:
                time.sleep(wait)
    return True


def accuracy(agent: str, ids: list[str] | None) -> tuple[int, int]:
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in (RESULTS / agent).glob("*.json")]
    recs = [r for r in recs if not ids or r["id"] in ids]
    return sum(r["correct"] for r in recs), len(recs)


def rescore() -> None:
    qs = {q["id"]: q for q in load_questions()}
    for a in AGENTS:
        for path in sorted((RESULTS / a).glob("*.json")):
            rec = json.loads(path.read_text(encoding="utf-8"))
            q = qs.get(rec["id"])
            if not q:
                continue
            ok, why = score(q["expected"], rec, expected_rows(q), leak_checker(q))
            rec.update(correct=ok, why=why, expected=q["expected"], category=q["category"], lang=q["lang"])
            path.write_text(json.dumps(rec, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("Puanlar yeniden hesaplandı.")


def sleep_until_tomorrow(started_on: date) -> None:
    """Bütçe bugün dolduysa yerel gece yarısını, Groq hâlâ reddediyorsa bir saat bekle."""
    now = datetime.now()
    if date.today() == started_on:
        until = datetime.combine(started_on + timedelta(days=1), datetime.min.time()) + timedelta(minutes=5)
    else:
        until = now + timedelta(hours=1)
    print(f"Bekleniyor: {until:%Y-%m-%d %H:%M}", flush=True)
    time.sleep(max(60, (until - now).total_seconds()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--agent", choices=[*AGENTS, "both"], default="both")
    parser.add_argument("--ids", nargs="*")
    parser.add_argument("--budget", type=int, default=180_000, help="günlük planlayıcı token bütçesi")
    parser.add_argument("--rerun", action="store_true", help="önbelleği yok say")
    parser.add_argument("--rescore", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--ids-file", type=Path, help="her satırda bir soru id'si")
    parser.add_argument("--results-dir", type=Path, help="varsayılan eval/results")
    parser.add_argument("--wait", action="store_true", help="bütçe dolunca bekleyip ertesi gün devam et")
    parser.add_argument("--min-accuracy", type=float, help="altındaysa çıkış kodu 1 (CI)")
    args = parser.parse_args()

    global RESULTS, USAGE_LOG
    if args.results_dir:
        RESULTS = args.results_dir
        USAGE_LOG = RESULTS / "usage.jsonl"
    ids = args.ids
    if args.ids_file:
        ids = [l.strip() for l in args.ids_file.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]

    if args.rescore:
        rescore()
    elif args.report:
        from eval.report import write_report
        print(write_report())
    else:
        agents = list(AGENTS) if args.agent == "both" else [args.agent]
        while True:
            started_on = date.today()
            finished = run(agents, ids, args.budget, args.rerun)
            if finished or not args.wait:
                break
            sleep_until_tomorrow(started_on)
        if finished and not args.results_dir and not ids:
            from eval.report import write_report
            print(write_report())
        if args.min_accuracy is not None:
            failed = not finished
            for a in agents:
                ok, n = accuracy(a, ids)
                rate = ok / n if n else 0.0
                print(f"{a}: {ok}/{n} doğru (%{100 * rate:.0f}), eşik %{100 * args.min_accuracy:.0f}")
                failed |= rate < args.min_accuracy
            sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
