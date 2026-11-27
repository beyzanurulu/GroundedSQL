"""Olist ve REES46 ham verisini DuckDB'ye yükler.

Kullanım:
    python scripts/download_data.py              # önce veriyi indir
    python scripts/load_raw.py                   # Olist + REES46
    python scripts/load_raw.py --skip-rees       # sadece Olist (hızlı)
    python scripts/load_raw.py --db C:/tmp/ci.duckdb --rees-csv ornek.csv   # başka veritabanı / küçük örnek

- Olist CSV'leri `raw_olist` şemasına tablo olarak yüklenir (her çalıştırmada yeniden).
- REES46 CSV'si (~42M satır, 5,7 GB) bir kez parquet'e çevrilir. `raw_rees.events`
  bu parquet dosyasına bakan bir view'dur, veri veritabanına kopyalanmaz.
  Parquet zaten varsa ve CSV'den yeniyse çeviri atlanır.
"""
import argparse
import os
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


def default_db() -> str:
    """DUCKDB_PATH'i dbt ile aynı şekilde çözer: göreli yol analytics/ klasörüne göre."""
    env = os.environ.get("DUCKDB_PATH")
    if not env:
        return str(ROOT / "warehouse.duckdb")
    return env if Path(env).is_absolute() else str((ROOT / "analytics" / env).resolve())

# REES46 kolonlarını açıkça tipliyoruz: otomatik tespit 42M satırda yavaş ve
# event_time'ı ("2019-10-01 00:00:04 UTC") metin olarak bırakıyor.
REES_COLUMNS = {
    "event_time": "VARCHAR",
    "event_type": "VARCHAR",
    "product_id": "BIGINT",
    "category_id": "BIGINT",
    "category_code": "VARCHAR",
    "brand": "VARCHAR",
    "price": "DOUBLE",
    "user_id": "BIGINT",
    "user_session": "VARCHAR",
}


def table_name(csv: Path) -> str:
    # olist_order_items_dataset.csv -> order_items
    return csv.name.removeprefix("olist_").removesuffix(".csv").removesuffix("_dataset")


def load_olist(con: duckdb.DuckDBPyConnection, olist_dir: Path) -> None:
    csvs = sorted(olist_dir.glob("*.csv"))
    if not csvs:
        sys.exit(f"Hata: {olist_dir} içinde CSV yok. Önce `python scripts/download_data.py` çalıştır.")
    con.execute("CREATE SCHEMA IF NOT EXISTS raw_olist")
    for csv in csvs:
        name = table_name(csv)
        con.execute(
            f"CREATE OR REPLACE TABLE raw_olist.{name} AS SELECT * FROM read_csv_auto(?)",
            [str(csv)],
        )


def convert_rees(csv: Path, parquet: Path) -> None:
    if parquet.exists() and parquet.stat().st_mtime >= csv.stat().st_mtime:
        print(f"{parquet.name} güncel, çeviri atlandı.")
        return
    print(f"{csv.name} -> {parquet.name} (birkaç dakika sürebilir)...")
    columns = ", ".join(f"'{k}': '{v}'" for k, v in REES_COLUMNS.items())
    tmp = parquet.with_suffix(".parquet.tmp")
    con = duckdb.connect()  # bellek içi; dönüşüm warehouse'u kilitlemesin
    con.execute(
        f"""
        COPY (
            SELECT
                strptime(event_time, '%Y-%m-%d %H:%M:%S UTC') AS event_time,  -- UTC
                * EXCLUDE (event_time)
            FROM read_csv(?, header = true, columns = {{{columns}}})
        ) TO '{tmp.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
        """,
        [str(csv)],
    )
    con.close()
    os.replace(tmp, parquet)


def load_rees(con: duckdb.DuckDBPyConnection, csv: Path) -> None:
    parquet = csv.with_suffix(".parquet")
    if csv.exists():
        convert_rees(csv, parquet)
    elif not parquet.exists():
        sys.exit(f"Hata: {csv} ya da {parquet} yok. Önce `python scripts/download_data.py` çalıştır.")
    con.execute("CREATE SCHEMA IF NOT EXISTS raw_rees")
    # Mutlak yol: dbt analytics/ klasöründen çalıştığı için göreli yol orada bozulur.
    con.execute(
        f"CREATE OR REPLACE VIEW raw_rees.events AS SELECT * FROM read_parquet('{parquet.resolve().as_posix()}')"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=default_db())
    parser.add_argument("--olist-dir", type=Path, default=ROOT / "data" / "olist")
    parser.add_argument("--rees-csv", type=Path, default=ROOT / "data" / "rees46" / "2019-Oct.csv")
    parser.add_argument("--skip-rees", action="store_true", help="REES46'yı yükleme")
    args = parser.parse_args()

    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(args.db)
    load_olist(con, args.olist_dir)
    if not args.skip_rees:
        load_rees(con, args.rees_csv)

    rows = con.execute(
        """
        SELECT table_schema, table_name, table_type
        FROM information_schema.tables
        WHERE table_schema IN ('raw_olist', 'raw_rees')
        ORDER BY 1, 2
        """
    ).fetchall()
    print(f"-> {args.db}")
    for schema, name, kind in rows:
        n = con.execute(f"SELECT count(*) FROM {schema}.{name}").fetchone()[0]
        print(f"  {schema}.{name:<35} {n:>12,}  {'(view)' if kind == 'VIEW' else ''}")
    con.close()


if __name__ == "__main__":
    main()
