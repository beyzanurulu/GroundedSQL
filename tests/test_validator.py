"""agent/validator.py ve executor güvenliği. LLM yok."""
from pathlib import Path

import pytest

from agent.compiler import load_spec
from agent.validator import validate_sql

SPEC = load_spec()
from agent.executor import warehouse_path  # noqa: E402

DB = warehouse_path()  # DUCKDB_PATH dahil (CI küçük veritabanı kullanır)


@pytest.mark.parametrize("sql", [
    "select count(*) from marts.fct_orders",
    "with x as (select * from marts.fct_orders) select count(*) from x",
    "select a.order_id from marts.fct_orders a join marts.dim_customer c using (customer_key)",
    "select 1 from marts.fct_orders union all select 1 from marts.fct_order_items",
    "select year, count(*) from marts.fct_orders f join marts.dim_date d on d.date = f.order_date group by 1",
])
def test_allowed(sql):
    v = validate_sql(sql, SPEC)
    assert v.ok, v.errors


@pytest.mark.parametrize("sql, fragment", [
    ("delete from marts.fct_orders", "SELECT"),
    ("drop table marts.fct_orders", "SELECT"),
    ("create table x as select 1", "SELECT"),
    ("insert into marts.fct_orders select * from marts.fct_orders", "SELECT"),
    ("attach 'x.duckdb' as y", "SELECT"),
    ("copy (select 1) to 'x.csv'", "SELECT"),
    ("pragma database_list", "SELECT"),
    ("set threads = 1", "SELECT"),
    ("select 1; select 2", "Tek bir ifade"),
    ("select * from read_csv('PLAN.md')", "Tablo fonksiyonu"),
    ("select * from 'data/rees46/2019-Oct.parquet'", "İzinli olmayan tablo"),
    ("select * from raw_rees.events", "İzinli olmayan tablo"),
    ("select * from raw_olist.customers", "İzinli olmayan tablo"),
    ("select * from staging.stg_olist__orders", "İzinli olmayan tablo"),
    ("select * from information_schema.tables", "İzinli olmayan tablo"),
    ("select * from fct_orders", "İzinli olmayan tablo"),
    ("select getenv('HOME')", "Yasak fonksiyon"),
    ("select * from other.marts.fct_orders", "Katalog"),
    ("select * from marts.fct_orders where order_id in (select order_id from raw_olist.orders)", "İzinli olmayan tablo"),
])
def test_blocked(sql, fragment):
    v = validate_sql(sql, SPEC)
    assert not v.ok
    assert any(fragment in e for e in v.errors), v.errors


def test_cross_domain_blocked_only_when_single_domain():
    sql = "select * from marts.fct_orders, marts.fct_events limit 1"
    assert not validate_sql(sql, SPEC, single_domain=True).ok
    assert validate_sql(sql, SPEC, single_domain=False).ok


def test_shared_calendar_is_not_a_second_domain():
    v = validate_sql("select d.year, count(*) from marts.fct_events f join marts.dim_date d on d.date = f.event_date group by 1", SPEC)
    assert v.ok and v.domains == {"behavior"}


def test_deny_columns():
    deny = {"customer_unique_id", "user_id"}
    assert not validate_sql("select customer_unique_id from marts.fct_orders", SPEC, deny_columns=deny).ok
    assert not validate_sql("select * from marts.fct_orders", SPEC, deny_columns=deny).ok
    assert validate_sql("select order_id from marts.fct_orders", SPEC, deny_columns=deny).ok


@pytest.mark.skipif(not DB.exists(), reason="warehouse.duckdb yok")
def test_executor_blocks_file_access_even_if_validator_were_bypassed():
    from agent.executor import ExecutionError, run_query
    for sql in ["select * from read_csv('PLAN.md')", "select count(*) from raw_rees.events"]:
        with pytest.raises(ExecutionError):
            run_query(sql)


@pytest.mark.skipif(not DB.exists(), reason="warehouse.duckdb yok")
def test_executor_refuses_exploding_join():
    from agent.executor import ExecutionError, run_query
    with pytest.raises(ExecutionError, match="pahalı"):
        run_query("select count(*) from marts.fct_order_items a, marts.fct_order_items b")
