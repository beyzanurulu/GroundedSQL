"""Dashboard için küçük bir DuckDB dosyası üretir: dashboard/dashboard.duckdb.

Kullanım:
    python scripts/export_dashboard_db.py

Neden ayrı bir dosya:
- Metabase'in DuckDB sürücüsü (DuckDB 1.5.x) warehouse.duckdb'nin (DuckDB 2.x)
  dosya formatını okuyamıyor; bu dosya 1.5 formatında yazılıyor.
- Metabase dosyayı açık tutar; warehouse'u kilitleyip dbt'yi durdurmasın.
- 3,7 GB yerine birkaç yüz KB: sadece dashboard'un gösterdiği özet tablolar.

Her tablo metrics/metrics.yml'deki metriklerden agent/compiler.py ile derleniyor.
Yani dashboard'daki sayılar ajanın kullanacağı tanımlarla birebir aynı.
"""
import os
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from agent.compiler import compile_metric, load_spec  # noqa: E402

OUT = ROOT / "dashboard" / "dashboard.duckdb"
STORAGE_VERSION = "v1.5.0"  # Metabase DuckDB sürücüsü 1.5.x


def warehouse_path() -> Path:
    env = os.environ.get("DUCKDB_PATH")
    if not env:
        return ROOT / "warehouse.duckdb"
    return Path(env) if Path(env).is_absolute() else (ROOT / "analytics" / env).resolve()


def metrics_table(spec: dict, metrics: list[str], dims: list[str], where: str | None = None) -> str:
    """Aynı boyutlarla gruplanmış birden fazla metriği tek tabloda birleştirir."""
    parts = [f"m{i} as (\n{compile_metric(spec, m, dims, where)}\n)" for i, m in enumerate(metrics)]
    sql = "with " + ",\n".join(parts) + "\nselect * from m0"
    for i in range(1, len(metrics)):
        sql += f"\nfull join m{i} using ({', '.join(dims)})" if dims else f"\ncross join m{i}"
    return sql


def main() -> None:
    spec = load_spec()
    orders = spec["domains"]["orders"]
    reliable = (
        f"dim_date.date between date '{orders['reliable_start']}' and date '{orders['reliable_end']}'"
    )

    tables = {
        # Sipariş alanı (Olist), sürekli veri dönemi: 2017-01 .. 2018-08
        "orders_kpi": metrics_table(
            spec, ["gmv", "order_count", "average_order_value", "late_delivery_rate", "avg_review_score"], [], reliable
        ),
        "orders_monthly": metrics_table(
            spec,
            ["gmv", "order_count", "average_order_value", "late_delivery_rate", "avg_review_score", "cancellation_rate"],
            ["year_month"],
            reliable,
        ),
        "orders_by_state": metrics_table(
            spec,
            ["order_count", "gmv", "late_delivery_rate", "avg_delivery_days", "avg_review_score"],
            ["customer_state"],
            reliable,
        ),
        "review_by_delivery": metrics_table(spec, ["avg_review_score", "order_count"], ["delivery_status"], reliable),
        "orders_by_category": metrics_table(
            spec,
            ["gmv", "items_sold", "order_count", "avg_review_score", "late_delivery_rate"],
            ["product_category"],
            reliable,
        ),
        # Davranış alanı (REES46), 2019 Ekim
        "behavior_kpi": metrics_table(
            spec, ["session_count", "session_conversion_rate", "cart_abandonment_rate", "purchase_revenue"], []
        ),
        "behavior_category_funnel": metrics_table(
            spec,
            ["view_count", "cart_count", "purchase_count", "view_to_purchase_rate", "product_cart_abandonment_rate"],
            ["category"],
        ),
        "behavior_daily": metrics_table(
            spec, ["session_count", "session_conversion_rate", "cart_count", "purchase_count"], ["date"]
        ),
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    for p in (OUT, OUT.with_name(OUT.name + ".wal")):
        if p.exists():
            p.unlink()

    con = duckdb.connect()
    con.execute(f"attach '{warehouse_path().as_posix()}' as wh (read_only)")
    con.execute(f"attach '{OUT.as_posix()}' as dash (storage_version '{STORAGE_VERSION}')")
    con.execute("use wh")  # derlenen SQL'deki marts.* adları warehouse'a çözülsün
    for name, sql in tables.items():
        con.execute(f"create table dash.main.{name} as {sql}")
        n = con.execute(f"select count(*) from dash.main.{name}").fetchone()[0]
        print(f"  {name:<26} {n:>4} satır")
    con.execute("detach dash")
    con.close()
    print(f"-> {OUT} ({OUT.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
