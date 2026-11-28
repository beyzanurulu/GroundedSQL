"""metrics/metrics.yml için testler.

- Yapısal testler veritabanı istemez: referanslar, domain ayrımı, boyutlara ulaşılabilirlik.
- Veri testleri warehouse.duckdb üzerinde her metriği her izinli boyutla derleyip
  çalıştırır. Veritabanı yoksa atlanır.

Çalıştırma (proje kökünden):  pytest tests/test_metrics.py -q
"""
import os
import re
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from agent.compiler import compile_metric, load_spec

ROOT = Path(__file__).resolve().parent.parent
SPEC = load_spec()
METRICS = SPEC["metrics"]
METRIC_IDS = [m["name"] for m in METRICS]


def _db_path() -> Path:
    env = os.environ.get("DUCKDB_PATH")
    if not env:
        return ROOT / "warehouse.duckdb"
    return Path(env) if Path(env).is_absolute() else (ROOT / "analytics" / env).resolve()


def build_sql(metric: dict, dims: list[str]) -> str:
    return compile_metric(SPEC, metric["name"], dims)


# --------------------------------------------------------------------------------------
# Yapısal testler
# --------------------------------------------------------------------------------------
def test_metric_names_unique():
    assert len(METRIC_IDS) == len(set(METRIC_IDS))


def test_metric_count_in_planned_range():
    # Plan 12-15 öneriyordu; incelemedeki boşluklar kapatılınca 21 oldu. Üst sınır 22.
    domains = {m["domain"] for m in METRICS}
    assert domains == {"orders", "behavior"}
    assert 12 <= len(METRICS) <= 22


@pytest.mark.parametrize("metric", METRICS, ids=METRIC_IDS)
def test_metric_structure(metric):
    for key in ["name", "label", "domain", "model", "expression", "additive", "format", "description", "synonyms", "dimensions"]:
        assert key in metric, f"{metric['name']}: '{key}' eksik"
    assert re.fullmatch(r"[a-z][a-z0-9_]*", metric["name"])
    assert metric["domain"] in SPEC["domains"]
    model = SPEC["models"][metric["model"]]
    assert model["domain"] == metric["domain"], "metrik ile modeli aynı domain'de olmalı"
    assert model.get("time_column"), "metriğin modeli bir fact olmalı (time_column)"
    assert metric["synonyms"], "ajan eşleştirmesi için en az bir eş anlamlı gerekli"


@pytest.mark.parametrize("metric", METRICS, ids=METRIC_IDS)
def test_metric_dimensions_reachable_and_same_domain(metric):
    model = SPEC["models"][metric["model"]]
    for d in metric["dimensions"]:
        assert d in SPEC["dimensions"], f"tanımsız boyut: {d}"
        spec = SPEC["dimensions"][d]
        assert spec["domain"] == metric["domain"], f"{d} başka domain'den ({spec['domain']})"
        alias = spec["column"].split(".")[0]
        if alias == "f":
            assert metric["model"] in spec["models"], f"{d} kolonu {metric['model']} üzerinde yok"
        else:
            assert alias in model["joins"], f"{metric['model']} -> {alias} join'i tanımlı değil"


def test_dimensions_and_models_consistent():
    for name, d in SPEC["dimensions"].items():
        alias = d["column"].split(".")[0]
        if alias != "f":
            assert SPEC["models"][alias]["domain"] == d["domain"], name
    for name, m in SPEC["models"].items():
        for target, on in (m.get("joins") or {}).items():
            assert SPEC["models"][target]["domain"] in (m["domain"], "shared"), f"{name} -> {target}"
            assert "f." in on and f"{target}." in on, f"{name} -> {target}: join koşulu"


def test_filters_reference_known_named_filters():
    for m in METRICS:
        f = m.get("filter")
        if f and re.fullmatch(r"[a-z_]+", f):
            assert f in SPEC["filters"], f"{m['name']}: tanımsız filtre {f}"


def test_domain_periods_are_ordered():
    for name, d in SPEC["domains"].items():
        assert d["data_start"] <= d["reliable_start"] <= d["reliable_end"] <= d["data_end"], name


# --------------------------------------------------------------------------------------
# Veri testleri
# --------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def con():
    path = _db_path()
    if not path.exists():
        pytest.skip(f"{path} yok; önce load_raw.py ve dbt build")
    # Ajanla aynı bağlantı: DuckDB aynı süreçte aynı dosyaya farklı ayarlarla ikinci bağlantıya izin vermiyor.
    from agent.executor import connection
    c = connection().cursor()
    yield c
    c.close()


def _as_float(v):
    return float(v) if isinstance(v, (Decimal, int, float)) else v


@pytest.mark.parametrize("metric", METRICS, ids=METRIC_IDS)
def test_metric_total_runs(con, metric):
    (value,) = con.execute(build_sql(metric, [])).fetchone()
    assert value is not None, build_sql(metric, [])
    if metric["format"] == "percent":
        assert 0 <= value <= 1
    else:
        assert value > 0


@pytest.mark.parametrize("metric", METRICS, ids=METRIC_IDS)
def test_metric_by_each_dimension(con, metric):
    total = _as_float(con.execute(build_sql(metric, [])).fetchone()[0])
    for d in metric["dimensions"] + ["year_month"]:
        sql = build_sql(metric, [d])
        rows = con.execute(sql).fetchall()
        assert rows, sql
        if metric["additive"]:
            # Join'ler satır çoğaltmıyor: kırılımların toplamı = genel toplam.
            grouped = sum(_as_float(r[-1]) or 0 for r in rows)
            assert grouped == pytest.approx(total, rel=1e-9), sql


def test_compiler_joins_each_dimension_model_once():
    sql = compile_metric(SPEC, "gmv", ["seller_state", "seller_city", "year", "year_month"])
    assert sql.count("join marts.dim_seller") == 1
    assert sql.count("join marts.dim_date") == 1


def test_compiler_adds_date_join_for_where(con):
    sql = compile_metric(SPEC, "gmv", [], where="dim_date.year = 2017")
    assert "join marts.dim_date" in sql
    (v,) = con.execute(sql).fetchone()
    assert v > 0


@pytest.mark.parametrize("metric", METRICS, ids=METRIC_IDS)
def test_metric_has_data_in_reliable_period(con, metric):
    dom = SPEC["domains"][metric["domain"]]
    rows = {r[0]: r[1] for r in con.execute(build_sql(metric, ["year_month"])).fetchall()}
    first, last = dom["reliable_start"][:7], dom["reliable_end"][:7]
    assert first in rows and last in rows, f"{metric['name']}: {first} / {last} ayında veri yok"
