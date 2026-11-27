"""Bir .sql dosyasındaki "-- name: ..." ile ayrılmış sorguları sırayla çalıştırır.

Kullanım:
    python scripts/run_sql.py sql/exploration.sql            # hepsi
    python scripts/run_sql.py sql/exploration.sql 03         # adı "03" içerenler
    python scripts/run_sql.py sql/exploration.sql --db ci.duckdb

Veritabanı: --db, yoksa DUCKDB_PATH (göreli ise analytics/'e göre, dbt gibi), yoksa proje kökündeki warehouse.duckdb.
"""
import argparse
import os
import re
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


def split_queries(text: str) -> list[tuple[str, str]]:
    parts = re.split(r"^--\s*name:\s*(\S+)\s*$", text, flags=re.MULTILINE)
    # parts = [önsöz, ad1, sorgu1, ad2, sorgu2, ...]
    return [(parts[i], parts[i + 1].strip().rstrip(";")) for i in range(1, len(parts), 2)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sql_file", type=Path)
    parser.add_argument("name_filter", nargs="?", default="", help="sorgu adında aranacak metin")
    parser.add_argument("--db", default=default_db())
    args = parser.parse_args()

    sql_file = args.sql_file
    if not sql_file.exists() and (ROOT / sql_file).exists():
        sql_file = ROOT / sql_file  # proje kökü dışından çalıştırılırsa
    if not sql_file.exists():
        sys.exit(f"Hata: {args.sql_file} bulunamadı.")
    if not Path(args.db).exists():
        sys.exit(f"Hata: {args.db} bulunamadı. Önce `python scripts/download_data.py`, `python scripts/load_raw.py` ve `cd analytics; dbt build` çalıştır.")

    queries = split_queries(sql_file.read_text(encoding="utf-8"))
    selected = [(n, q) for n, q in queries if args.name_filter in n]
    if not selected:
        names = ", ".join(n for n, _ in queries)
        sys.exit(f"Hata: '{args.name_filter}' ile eşleşen sorgu yok. Mevcut sorgular: {names}")

    con = duckdb.connect(args.db, read_only=True)
    for name, query in selected:
        print(f"\n=== {name} ===")
        con.sql(query).show(max_rows=20, max_width=160)
    con.close()


if __name__ == "__main__":
    main()
