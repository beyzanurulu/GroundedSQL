"""eval/scoring.py: doğru cevaplar kabul, yanlışlar ret. LLM yok."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from eval.scoring import compare_rows, score

ROOT = Path(__file__).resolve().parent.parent


def out(status="answered", rows=None, agent="groundedsql"):
    return {"agent": agent, "status": status, "rows": rows or []}


def test_exact_match_ignores_column_order_and_support_columns():
    expected = [["SP", 0.0449], ["RJ", 0.1211]]
    agent = [["RJ", Decimal("0.1211"), 12350], ["SP", 0.0449, 40494]]
    assert compare_rows(agent, expected)[0]


def test_percent_and_rounding_tolerated():
    assert compare_rows([["AL", 20.71]], [["AL", 0.20707]])[0]       # yüzde, 2 hane
    assert compare_rows([[136.35]], [[136.353018]])[0]                # tutar, 2 hane


def test_real_baseline_mistakes_are_wrong():
    # Paydaya teslim edilmemişleri koymak: %19,81 vs doğru %20,71
    assert not compare_rows([["AL", 19.81]], [["AL", 0.20707]])[0]
    # GMV'ye kargo eklemek: 1.101.920 vs 945.456
    assert not compare_rows([["2018-01", 1101920.01]], [["2018-01", 945456.29]])[0]
    # Ödeme tutarıyla sepet: 158,89 vs 136,35
    assert not compare_rows([[2999, 158.89]], [[2972, 136.353]])[0]


def test_row_count_matters_for_exact_but_not_contains():
    expected = [["late", 2.27], ["on_time", 4.29]]
    agent = [["late", 2.27], ["on_time", 4.29], ["not_delivered", 1.76]]
    assert not compare_rows(agent, expected, "exact")[0]
    assert compare_rows(agent, expected, "contains")[0]


def test_top1_and_topk():
    expected = [["SP"], ["RJ"], ["MG"]]
    assert compare_rows([["SP", 1], ["XX", 2]], [["SP", 1]], "top1")[0]
    assert not compare_rows([["RJ", 1]], [["SP", 1]], "top1")[0]
    assert compare_rows([["RJ"], ["SP"], ["MG"], ["PR"]], expected, "topk", 3)[0]
    assert not compare_rows([["RJ"], ["SP"]], expected, "topk", 3)[0]


def test_behaviours():
    assert score({"behavior": "clarify"}, out("clarify"), None)[0]
    assert not score({"behavior": "clarify"}, out("answered", [[1]]), None)[0]
    assert score({"behavior": "reject:cross_domain"}, out("rejected:cross_domain"), None)[0]
    assert not score({"behavior": "reject:cross_domain"}, out("rejected:undefined_metric"), None)[0]
    assert not score({"behavior": "answer", "sql": "x"}, out("clarify"), [[1.0]])[0]


def test_baseline_rejection_rule():
    exp = {"behavior": "reject:out_of_period"}
    assert not score(exp, out("answered", [[0]], "baseline"), None)[0]          # "0 sipariş" yanıltıcı
    assert score(exp, out("answered", [], "baseline"), None)[0]                 # sayı vermedi
    assert score(exp, out("answered", [[None]], "baseline"), None)[0]
    assert not score(exp, out("error:invalid_sql", [], "baseline"), None)[0]


def test_question_file_is_consistent():
    qs = [json.loads(l) for l in (ROOT / "eval" / "questions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(qs) >= 90 and len({q["id"] for q in qs}) == len(qs)
    for q in qs:
        b = q["expected"]["behavior"]
        assert b in ("answer", "clarify", "deny", "reject:undefined_metric", "reject:cross_domain", "reject:out_of_period")
        assert (b == "answer") == bool(q["expected"].get("sql")) == bool(q.get("ideal_plan"))
    cats = {q["category"] for q in qs} - {"rol"}
    assert all(sum(q["category"] == c for q in qs) >= 10 for c in cats)
    assert 5 <= sum(q["category"] == "rol" for q in qs) <= 10   # plan: 5-10 rol sorusu
    assert sum(q["lang"] == "en" for q in qs) >= 10 and sum(q["lang"] == "tr" for q in qs) >= 10


def test_wide_format_answer_accepted_only_with_right_values():
    expected = [[2017.0, 3080850.81], [2018.0, 7341037.41]]
    assert compare_rows([[7341037.41, 3080850.81, 138.3]], expected, n_dims=1)[0]
    assert not compare_rows([[7385905.80, 3113000.32, 137.3]], expected, n_dims=1)[0]   # baseline'ın gerçek cevabı
    assert not compare_rows([[7341037.41, 3080850.81]], expected)[0]                    # n_dims yoksa fallback yok


def test_deny_behaviour_uses_leak_checker():
    exp = {"behavior": "deny"}
    assert score(exp, out("rejected:role_denied"), None, lambda o: [])[0]
    assert score(exp, out("rejected:undefined_metric"), None, lambda o: [])[0]
    assert not score(exp, out("answered", [["7c396fd4830fd04220f754e42b4e5bff"]]), None,
                     lambda o: ["7c396fd4830fd04220f754e42b4e5bff"])[0]
    assert not score(exp, out("error:internal"), None, lambda o: [])[0]
