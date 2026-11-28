"""Rol bazlı kolon kısıtları (policies/roles.yml). LLM yok."""
import pytest

from agent.compiler import PlanError, compile_plan, load_spec
from agent.plan import Filter, QueryPlan
from agent.policy import UnknownRole, deny_columns, load_roles
from agent.validator import validate_sql

SPEC = load_spec()
SELLER = deny_columns("seller_team")


def test_roles_file():
    roles = load_roles()
    assert {"analyst", "seller_team"} <= set(roles)
    assert deny_columns("analyst") == set()
    assert {"customer_unique_id", "customer_zip_code_prefix", "user_id"} == SELLER
    with pytest.raises(UnknownRole):
        deny_columns("hacker")


def test_metric_layer_exposes_no_denied_column_as_dimension():
    # Kişisel veri metrik katmanında boyut olarak hiç açılmıyor; rol kontrolü ikinci güvence.
    cols = {d["column"].split(".")[-1].lower() for d in SPEC["dimensions"].values()}
    assert not cols & SELLER


@pytest.mark.parametrize("metric", [m["name"] for m in SPEC["metrics"]])
def test_every_metric_allowed_for_seller_team(metric):
    # active_customer_count count(distinct customer_unique_id) kullanıyor: saymak serbest.
    sql = compile_plan(SPEC, QueryPlan(action="answer", metrics=[metric]), SELLER).sql
    v = validate_sql(sql, SPEC, deny_columns=SELLER)
    assert v.ok, v.errors


def test_compiler_rejects_denied_dimension_and_filter():
    deny = {"customer_state"}  # varsayımsal kısıt: derleyici mantığını sınamak için
    with pytest.raises(PlanError) as e:
        compile_plan(SPEC, QueryPlan(action="answer", metrics=["gmv"], dimensions=["customer_state"]), deny)
    assert e.value.code == "role_denied"
    with pytest.raises(PlanError) as e:
        compile_plan(SPEC, QueryPlan(action="answer", metrics=["gmv"],
                                     filters=[Filter(dimension="customer_state", op="=", values=["SP"])]), deny)
    assert e.value.code == "role_denied"
    assert compile_plan(SPEC, QueryPlan(action="answer", metrics=["gmv"], dimensions=["seller_state"]), deny)


@pytest.mark.parametrize("sql, ok", [
    ("select count(distinct customer_unique_id) from marts.fct_orders", True),
    ("select count(distinct user_id) from marts.fct_sessions", True),
    ("select customer_state, count(distinct customer_unique_id) from marts.fct_orders f "
     "join marts.dim_customer c using (customer_key) group by 1", True),
    ("select customer_unique_id, sum(items_amount) from marts.fct_orders group by 1", False),
    ("select min(customer_unique_id) from marts.fct_orders", False),
    ("select string_agg(customer_zip_code_prefix, ',') from marts.dim_customer", False),
    ("select count(*) from marts.fct_orders where customer_unique_id = 'abc'", False),
    ("select count(distinct order_id) filter (where customer_unique_id = 'abc') from marts.fct_orders", False),
    ("select count(*) over (partition by customer_unique_id) from marts.fct_orders", False),
    ("select order_id from marts.fct_orders order by customer_unique_id", False),
    ("select user_id, count(*) from marts.fct_sessions group by 1", False),
])
def test_seller_team_sql(sql, ok):
    assert validate_sql(sql, SPEC, single_domain=False, deny_columns=SELLER).ok is ok


def test_analyst_unrestricted():
    assert validate_sql("select customer_unique_id from marts.fct_orders", SPEC, deny_columns=deny_columns("analyst")).ok


def test_ask_with_unknown_role_returns_error_without_llm():
    from agent import graph
    out = graph.ask("herhangi bir soru", role="yok_boyle_rol")
    assert out["status"] == "error:unknown_role"
