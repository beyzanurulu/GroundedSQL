"""agent/compiler.py: plan -> SQL, plan doğrulama kuralları. LLM yok."""
from pathlib import Path

import duckdb
import pytest

from agent.compiler import PlanError, compile_plan, load_spec, suggest_metrics, sql_literal
from agent.plan import Filter, OrderBy, QueryPlan
from agent.validator import validate_sql

SPEC = load_spec()
from agent.executor import warehouse_path  # noqa: E402

DB = warehouse_path()  # DUCKDB_PATH dahil (CI küçük veritabanı kullanır)


def plan(**kw) -> QueryPlan:
    return QueryPlan(action="answer", **kw)


def error_code(p: QueryPlan) -> str:
    with pytest.raises(PlanError) as e:
        compile_plan(SPEC, p)
    return e.value.code


# ---- domain ve tanım kuralları ---------------------------------------------------------
def test_unknown_metric_suggests_nearest():
    with pytest.raises(PlanError) as e:
        compile_plan(SPEC, plan(metrics=["ciro"]))
    assert e.value.code == "undefined_metric"
    assert "gmv" in e.value.suggestions


def test_suggestions_use_synonyms():
    assert suggest_metrics(SPEC, "sepet terk")[0] in ("cart_abandonment_rate", "product_cart_abandonment_rate")
    assert "late_delivery_rate" in suggest_metrics(SPEC, "geç teslim")


def test_cross_domain_metrics_rejected():
    assert error_code(plan(metrics=["gmv", "view_count"])) == "cross_domain"


def test_cross_domain_dimension_rejected():
    assert error_code(plan(metrics=["cart_abandonment_rate"], dimensions=["seller_state"])) == "cross_domain"
    assert error_code(plan(metrics=["gmv"], dimensions=["brand"])) == "cross_domain"


def test_dimension_not_allowed_lists_options():
    with pytest.raises(PlanError) as e:
        compile_plan(SPEC, plan(metrics=["session_count"], dimensions=["category"]))
    assert e.value.code == "dimension_not_allowed"
    assert "year_month" in e.value.suggestions


def test_filter_dimension_also_checked():
    p = plan(metrics=["cancellation_rate"], filters=[Filter(dimension="product_category", op="=", values=["toys"])])
    assert error_code(p) == "dimension_not_allowed"


def test_realized_metric_with_canceled_filter_conflicts():
    p = plan(metrics=["order_count"], filters=[Filter(dimension="order_status", op="=", values=["canceled"])])
    assert error_code(p) == "filter_conflict"


def test_limits_on_metrics_and_dimensions():
    assert error_code(plan(metrics=["gmv", "order_count", "items_sold", "freight_share"])) == "too_many_metrics"
    assert error_code(plan(metrics=["gmv"], dimensions=["year", "customer_state", "product_category"])) == "too_many_dimensions"


# ---- dönem kuralları ---------------------------------------------------------------------
def test_out_of_period_rejected():
    assert error_code(plan(metrics=["order_count"], date_from="2019-01-01", date_to="2019-12-31")) == "out_of_period"
    assert error_code(plan(metrics=["view_count"], date_from="2018-01-01", date_to="2018-12-31")) == "out_of_period"


def test_partial_period_warns():
    c = compile_plan(SPEC, plan(metrics=["gmv"], date_from="2018-01-01", date_to="2018-12-31"))
    assert any("Kısmi dönem" in w for w in c.warnings)


def test_reliable_period_has_no_partial_warning():
    c = compile_plan(SPEC, plan(metrics=["gmv"], date_from="2017-01-01", date_to="2017-12-31"))
    assert not any("Kısmi dönem" in w for w in c.warnings)


def test_year_breakdown_without_range_warns():
    c = compile_plan(SPEC, plan(metrics=["gmv"], dimensions=["year"]))
    assert any("kısmi" in w.lower() for w in c.warnings)


def test_invalid_and_reversed_dates():
    assert error_code(plan(metrics=["gmv"], date_from="2017-13-01")) == "invalid_date"
    assert error_code(plan(metrics=["gmv"], date_from="2017-12-01", date_to="2017-01-01")) == "invalid_date"


# ---- SQL üretimi ---------------------------------------------------------------------------
def test_sql_literal_escapes_quotes():
    assert sql_literal("o'neil") == "'o''neil'"


def test_injection_in_filter_value_stays_a_literal():
    p = plan(metrics=["gmv"], filters=[Filter(dimension="customer_city", op="=", values=["x'); drop table t; --"])])
    sql = compile_plan(SPEC, p).sql
    assert validate_sql(sql, SPEC).ok
    assert "'x''); drop table t; --'" in sql


def test_date_range_uses_each_metric_time_column():
    c = compile_plan(SPEC, plan(metrics=["gmv", "cancellation_rate"], date_from="2017-01-01", date_to="2017-03-31"))
    assert "f.order_date >= date '2017-01-01'" in c.sql
    assert c.sql.count("f.order_date <= date '2017-03-31'") == 2


def test_filter_dimension_join_added_without_grouping():
    p = plan(metrics=["gmv"], filters=[Filter(dimension="customer_state", op="in", values=["SP", "RJ"])])
    sql = compile_plan(SPEC, p).sql
    assert "join marts.dim_customer dim_customer" in sql
    assert "dim_customer.customer_state in ('SP', 'RJ')" in sql
    assert "group by" not in sql


def test_order_by_must_be_in_result():
    assert error_code(plan(metrics=["gmv"], dimensions=["customer_state"],
                           order_by=OrderBy(field="order_count"))) == "invalid_order"


def test_limit_capped():
    c = compile_plan(SPEC, plan(metrics=["gmv"], dimensions=["seller_id"], limit=100000))
    assert c.sql.rstrip().endswith("limit 500")


def test_every_compiled_plan_passes_validator():
    for m in SPEC["metrics"]:
        dims = m["dimensions"][:1] + ["year_month"]
        c = compile_plan(SPEC, plan(metrics=[m["name"]], dimensions=dims))
        v = validate_sql(c.sql, SPEC)
        assert v.ok, (m["name"], v.errors)
        assert v.domains == {m["domain"]}


# ---- sonuç doğruluğu (warehouse varsa) -------------------------------------------------
@pytest.fixture(scope="module")
def con():
    if not DB.exists():
        pytest.skip("warehouse.duckdb yok")
    # Ajanla aynı bağlantı: DuckDB aynı süreçte aynı dosyaya farklı ayarlarla ikinci bağlantıya izin vermiyor.
    from agent.executor import connection
    c = connection().cursor()
    yield c
    c.close()


def test_multi_metric_join_matches_single_metrics(con):
    both = compile_plan(SPEC, plan(metrics=["gmv", "order_count"], dimensions=["year"]))
    rows = {r[0]: r[1:] for r in con.execute(both.sql).fetchall()}
    gmv = dict(con.execute(compile_plan(SPEC, plan(metrics=["gmv"], dimensions=["year"])).sql).fetchall())
    orders = dict(con.execute(compile_plan(SPEC, plan(metrics=["order_count"], dimensions=["year"])).sql).fetchall())
    assert {y: (gmv[y], orders[y]) for y in gmv} == rows


def test_date_range_total_equals_sum_of_months(con):
    total = con.execute(compile_plan(SPEC, plan(metrics=["gmv"], date_from="2017-01-01", date_to="2017-06-30")).sql).fetchone()[0]
    months = con.execute(compile_plan(SPEC, plan(metrics=["gmv"], dimensions=["year_month"],
                                                 date_from="2017-01-01", date_to="2017-06-30")).sql).fetchall()
    assert len(months) == 6
    assert sum(m[1] for m in months) == total
