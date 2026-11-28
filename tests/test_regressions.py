"""6. hafta incelemesinde bulunan hataların regresyon testleri. LLM çağrısı yok."""
from pathlib import Path

import pytest

from agent.baseline import extract_sql
from agent.compiler import PlanError, compile_plan, load_spec
from agent.plan import Filter, QueryPlan
from agent.validator import validate_sql

SPEC = load_spec()
from agent.executor import warehouse_path  # noqa: E402

DB = warehouse_path()  # DUCKDB_PATH dahil (CI küçük veritabanı kullanır)
needs_db = pytest.mark.skipif(not DB.exists(), reason="warehouse.duckdb yok")


def plan(**kw) -> QueryPlan:
    return QueryPlan(action="answer", **kw)


# ---- derleyici -------------------------------------------------------------------------
@needs_db
def test_multi_metric_null_dimension_is_one_row():
    from agent.executor import run_query
    sql = compile_plan(SPEC, plan(metrics=["gmv", "cancellation_rate"], dimensions=["payment_type"])).sql
    rows = run_query(sql).rows
    assert sum(1 for r in rows if r[0] is None) == 1
    assert len({r[0] for r in rows}) == len(rows)


@pytest.mark.parametrize("metric, flt", [
    ("view_count", Filter(dimension="year", op="=", values=["2018"])),
    ("gmv", Filter(dimension="year", op="=", values=["2020"])),
    ("gmv", Filter(dimension="year_month", op="=", values=["2019-03"])),
    ("gmv", Filter(dimension="year_quarter", op="in", values=["2015-Q1", "2015-Q2"])),
    ("gmv", Filter(dimension="year", op=">", values=["2018"])),
])
def test_time_dimension_filter_out_of_period(metric, flt):
    with pytest.raises(PlanError) as e:
        compile_plan(SPEC, plan(metrics=[metric], filters=[flt]))
    assert e.value.code == "out_of_period"


def test_time_dimension_filter_partial_period_warns():
    c = compile_plan(SPEC, plan(metrics=["gmv"], filters=[Filter(dimension="year", op="=", values=["2018"])]))
    assert any("Kısmi dönem" in w for w in c.warnings)


def test_bad_time_filter_value_is_retryable_error():
    with pytest.raises(PlanError) as e:
        compile_plan(SPEC, plan(metrics=["gmv"], filters=[Filter(dimension="year", op="=", values=["geçen yıl"])]))
    assert e.value.code == "invalid_filter"


def test_partial_years_named_in_year_breakdown():
    c = compile_plan(SPEC, plan(metrics=["gmv"], dimensions=["year"], date_from="2016-01-01", date_to="2018-12-31"))
    w = next(w for w in c.warnings if w.startswith("Kısmi gruplar"))
    assert "2016" in w and "2018" in w and "2017" not in w


def test_month_of_year_breakdown_warns():
    c = compile_plan(SPEC, plan(metrics=["order_count"], dimensions=["month"]))
    assert any("yıllar arası birleşik" in w for w in c.warnings)


def test_unordered_breakdown_sorted_by_metric_and_truncation_detectable():
    sql = compile_plan(SPEC, plan(metrics=["gmv"], dimensions=["customer_city"])).sql
    assert "order by gmv desc" in sql and sql.rstrip().endswith("limit 501")


@needs_db
def test_truncated_flag_set_for_large_breakdowns():
    from agent.executor import run_query
    r = run_query(compile_plan(SPEC, plan(metrics=["gmv"], dimensions=["customer_city"])).sql)
    assert r.truncated and len(r.rows) == 500
    assert r.rows[0][0] == "sao paulo"


def test_ratio_breakdown_has_support_column():
    sql = compile_plan(SPEC, plan(metrics=["product_cart_abandonment_rate"], dimensions=["category"])).sql
    assert "as product_cart_abandonment_rate_n" in sql
    assert "_n" not in compile_plan(SPEC, plan(metrics=["product_cart_abandonment_rate"])).sql


def test_unknown_placeholder_warning():
    c = compile_plan(SPEC, plan(metrics=["purchase_count"], dimensions=["brand"]))
    assert any("'unknown'" in w for w in c.warnings)


def test_empty_plan_code():
    with pytest.raises(PlanError) as e:
        compile_plan(SPEC, plan(metrics=[]))
    assert e.value.code == "empty_plan"


# ---- akış ---------------------------------------------------------------------------------
def test_misnamed_metric_is_retried_once_then_rejected():
    from agent.graph import after_compile
    err = {"code": "undefined_metric", "message": "x", "suggestions": ["gmv"]}
    assert after_compile({"error": err, "attempts": 1}) == "retry"
    assert after_compile({"error": err, "attempts": 2}) == "respond"
    assert after_compile({"error": {**err, "code": "cross_domain"}, "attempts": 1}) == "respond"


def test_ask_never_raises(monkeypatch):
    from agent import graph

    class Boom:
        def invoke(self, *_):
            raise RuntimeError("bağlantı koptu")

    monkeypatch.setattr(graph, "_graph", Boom())
    out = graph.ask("herhangi bir soru")
    assert out["status"] == "error:internal"
    assert "bağlantı koptu" in out["error"]["message"]


@needs_db
def test_time_dimension_values_normalized():
    from agent.catalog import normalize_filters
    fixed, problems = normalize_filters(SPEC, [Filter(dimension="day_of_week", op="=", values=["monday"]),
                                               Filter(dimension="year_quarter", op="=", values=["2017-q4"])])
    assert [f.values for f in fixed] == [["Monday"], ["2017-Q4"]]
    assert not problems


# ---- doğrulayıcı ---------------------------------------------------------------------------
@pytest.mark.parametrize("sql", [
    "with pg_settings as (select * from pg_settings) select * from pg_settings",
    "with duckdb_columns as (select * from duckdb_columns) select * from duckdb_columns",
    "with sqlite_master as (select * from sqlite_master) select * from sqlite_master",
    "select * from (with duckdb_views as (select 1 x) select * from duckdb_views) a, duckdb_views",
    "select count(*) from (select unnest(generate_series(1, 30000000)) x)",
    "select count(*) from (select unnest(range(200000000)) x)",
    "select length(repeat('x', 300000000))",
])
def test_validator_blocks_review_bypasses(sql):
    assert not validate_sql(sql, SPEC, single_domain=False).ok


@pytest.mark.parametrize("sql", [
    "with recursive r(n) as (select 1 union all select n + 1 from r where n < 3) select * from r",
    "with x as (select order_id from marts.fct_orders) select * from x a join x b using (order_id)",
    "with a as (select 1 as v), b as (select v from a) select * from b",
])
def test_validator_keeps_legit_ctes(sql):
    v = validate_sql(sql, SPEC, single_domain=False)
    assert v.ok, v.errors


def test_deny_columns_row_struct_and_columns_regex():
    deny = {"customer_unique_id"}
    assert not validate_sql("select f from marts.fct_orders f limit 1", SPEC, deny_columns=deny).ok
    assert not validate_sql("select fct_orders from marts.fct_orders", SPEC, deny_columns=deny).ok
    assert not validate_sql("select columns('customer_.*') from marts.fct_orders", SPEC, deny_columns=deny).ok
    assert validate_sql("select f.order_id from marts.fct_orders f", SPEC, deny_columns=deny).ok


@needs_db
def test_executor_settings_locked():
    from agent.executor import ExecutionError, run_query
    with pytest.raises(ExecutionError):
        run_query("set memory_limit = '50GB'")


# ---- baseline ------------------------------------------------------------------------------
@pytest.mark.parametrize("text, expected", [
    ("```sql\nselect 1\n```", "select 1"),
    ("```duckdb\nselect 1\n```", "select 1"),
    ("```sqlite\nselect 1;\n```", "select 1"),
    ("```sql\nselect 1", "select 1"),
    ("```\nselect 1\n```\nbaşka metin ```sql\nselect 2\n```", "select 1"),
    ("select 1;", "select 1"),
])
def test_extract_sql(text, expected):
    assert extract_sql(text) == expected


def test_prompts_format_without_key_errors():
    # Prompt'taki örnek JSON'lar {{ }} ile kaçırılmalı; yoksa .format() KeyError verir.
    from agent.graph import UNDERSTAND_PROMPT
    text = UNDERSTAND_PROMPT.format(catalog="KATALOG")
    assert "KATALOG" in text and '{dimension: month, op: "<=", values: ["8"]}' in text


def test_group_sizes_moves_small_groups_out_of_main_result():
    from agent.graph import group_sizes
    state = {"plan": {"dimensions": ["category"]}}
    records = [{"category": "stationery", "rate": 0.69, "rate_n": 85},
               {"category": "electronics", "rate": 0.48, "rate_n": 452416},
               {"category": "kids", "rate": 0.65, "rate_n": 1835}]
    out = group_sizes(state, records)
    assert [r["category"] for r in out["sonuç"]] == ["electronics", "kids"]
    assert [r["category"] for r in out["küçük_gruplar_ayrı"]] == ["stationery"]
    assert out["en_büyük_grup"].startswith("electronics")
    assert group_sizes({"plan": {"dimensions": []}}, records)["sonuç"] == records


def test_group_sizes_keeps_ranked_rows_in_place():
    from agent.graph import group_sizes
    state = {"plan": {"dimensions": ["customer_state"], "order_by": {"field": "late_delivery_rate"}, "limit": 5}}
    records = [{"customer_state": "AL", "late_delivery_rate": 0.21, "late_delivery_rate_n": 198},
               {"customer_state": "RR", "late_delivery_rate": 0.17, "late_delivery_rate_n": 18}]
    out = group_sizes(state, records)
    assert out["sonuç"] == records
    assert out["az_veriye_dayanan"] == ["RR"]
    assert "küçük_gruplar_ayrı" not in out


@needs_db
def test_compiled_multi_metric_not_blocked_by_cost_guard():
    # DuckDB gruplanmış CTE join'lerinin tahminini milyarlara çıkarıyordu (gerçekte 5 satır).
    from agent.executor import estimate_cost, run_query
    sql = compile_plan(SPEC, plan(metrics=["order_count", "average_order_value"], dimensions=["payment_type"])).sql
    assert estimate_cost(sql, strict=False) < 2_000_000_000
    assert len(run_query(sql, strict_cost=False).rows) == 5
    # LLM'in yazdığı SQL için katı mod hâlâ cross join'i durduruyor
    assert estimate_cost("select count(*) from marts.fct_order_items a, marts.fct_order_items b", strict=False) > 2_000_000_000
