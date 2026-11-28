"""Canlı demo için küçük veritabanı: demo/warehouse.duckdb.

    python scripts/build_demo_db.py            # warehouse.duckdb'den, REES46 ilk 3 gün

- Olist marts tabloları olduğu gibi (küçük).
- REES46 marts tabloları sadece 1-3 Ekim 2019 (oturum tarihine göre); ürün boyutu
  bu haftada görülen ürünlerle sınırlı.
- Sadece marts şeması: ajan zaten başka bir şemaya erişemiyor.
Ajan demo/metrics_overrides.yml ile çalışmalı (METRICS_OVERRIDES), yoksa REES46 için
4-31 Ekim soruları boş sonuç döner.
"""
import os
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")

OUT = ROOT / "demo" / "warehouse.duckdb"
LAST_DAY = "2019-10-03"


def warehouse_path() -> Path:
    env = os.environ.get("DUCKDB_PATH")
    if not env:
        return ROOT / "warehouse.duckdb"
    return Path(env) if Path(env).is_absolute() else (ROOT / "analytics" / env).resolve()


TABLES = {
    # Olist
    "fct_orders": "select * from wh.marts.fct_orders",
    "fct_order_items": "select * from wh.marts.fct_order_items",
    "dim_customer": "select * from wh.marts.dim_customer",
    "dim_product": "select * from wh.marts.dim_product",
    "dim_seller": "select * from wh.marts.dim_seller",
    "dim_date": "select * from wh.marts.dim_date",
    # REES46, ilk hafta
    "fct_events": f"select * from wh.marts.fct_events where event_date <= date '{LAST_DAY}'",
    "fct_sessions": f"select * from wh.marts.fct_sessions where session_date <= date '{LAST_DAY}'",
    "fct_session_products": f"select * from wh.marts.fct_session_products where session_date <= date '{LAST_DAY}'",
    "dim_rees_product": f"""select * from wh.marts.dim_rees_product
                            where product_id in (select distinct product_id from wh.marts.fct_events
                                                 where event_date <= date '{LAST_DAY}')""",
}


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    for p in (OUT, OUT.with_name(OUT.name + ".wal")):
        if p.exists():
            p.unlink()
    con = duckdb.connect(str(OUT))
    con.execute(f"attach '{warehouse_path().as_posix()}' as wh (read_only)")
    con.execute("create schema marts")
    for name, sql in TABLES.items():
        con.execute(f"create table marts.{name} as {sql}")
        n = con.execute(f"select count(*) from marts.{name}").fetchone()[0]
        print(f"  marts.{name:<22} {n:>12,}")
    con.execute("detach wh")
    con.execute("checkpoint")
    con.close()
    print(f"-> {OUT} ({OUT.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
