"""TPC-DS verisini DuckDB'nin tpcds eklentisiyle üretir.

Kullanım:
    python scripts/generate_data.py [scale_factor] [db_path]

    python scripts/generate_data.py 1          # ~1 GB, geliştirme
    python scripts/generate_data.py 0.01       # CI için küçük veri

Not: Var olan veritabanı dosyası SİLİNİR ve sıfırdan oluşturulur. dbt modelleri
ve snapshot'lar da bu dosyada durduğu için, veriyi yeniden ürettikten sonra
`dbt build` (ve gerekiyorsa `dbt snapshot`) tekrar çalıştırılmalıdır.
"""
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")

sf = float(sys.argv[1]) if len(sys.argv) > 1 else 1
db_path = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "warehouse.duckdb"

db_path.parent.mkdir(parents=True, exist_ok=True)
for p in (db_path, db_path.with_name(db_path.name + ".wal")):
    if p.exists():
        p.unlink()

con = duckdb.connect(str(db_path))
con.execute("INSTALL tpcds; LOAD tpcds;")
con.execute("CREATE SCHEMA IF NOT EXISTS raw;")
con.execute(f"CALL dsdgen(sf={sf}, schema='raw')")

# TPC-DS statik bir veri seti: müşteri değişikliklerini kendimiz simüle ediyoruz
# (scripts/simulate_changes.py). Her değişikliğin "ne zaman" olduğunu burada tutarız;
# stg_customer bu tablodan updated_at kolonunu türetir, snapshot onu kullanır.
con.execute(
    """
    CREATE TABLE raw.customer_updates (
        c_customer_sk   BIGINT    NOT NULL,
        old_addr_sk     BIGINT,
        new_addr_sk     BIGINT    NOT NULL,
        updated_at      TIMESTAMP NOT NULL
    )
    """
)

rows = con.execute(
    """
    SELECT table_name, estimated_size
    FROM duckdb_tables() WHERE schema_name = 'raw' ORDER BY table_name
    """
).fetchall()
print(f"sf={sf} -> {db_path}")
for name, n in rows:
    print(f"  raw.{name:<25} {n:>12,}")
con.close()
