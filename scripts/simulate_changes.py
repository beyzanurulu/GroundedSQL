"""Müşteri adres değişikliklerini simüle eder (SCD Type 2 demosu için).

TPC-DS verisi statik olduğu için müşteriler hiç taşınmaz. Bu script rastgele
seçilen müşterileri FARKLI bir eyaletteki adrese taşır:

  1. raw.customer.c_current_addr_sk güncellenir
  2. raw.customer_updates tablosuna değişikliğin tarihi (--as-of) yazılır

Sonra `dbt snapshot` çalıştırılınca bu müşteriler için yeni satırlar oluşur.
--as-of tarihi geçmişte olduğu için (satışlar 1998-2003 arası) daha önce
yüklenmiş fct_web_sales satırlarının customer_key'i eskir; bu yüzden ardından
`dbt build --full-refresh -s dim_customer+` çalıştırılmalıdır (dim_customer'ı ve
ona bağlı iki fact'i birlikte yeniden kurar).

Birden fazla simülasyon yapılacaksa her birinin arasında `dbt snapshot` çalışmalı
(script bunu kontrol eder) ve her seferinde daha ileri bir --as-of verilmelidir.
Aynı --seed aynı müşterileri seçer; farklı müşteriler için farklı --seed ver.

Kullanım:
    python scripts/simulate_changes.py [--n 300] [--as-of 2001-07-01] [--seed 42]
"""
import argparse
import sys
from datetime import date, datetime
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


def positive_int(value: str) -> int:
    n = int(value)
    if n <= 0:
        raise argparse.ArgumentTypeError("pozitif bir sayı olmalı")
    return n


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--n", type=positive_int, default=300, help="taşınacak müşteri sayısı")
    # Sadece tarih kabul ediyoruz: taşınma gece yarısı olur, o günün satışları yeni adrese düşer.
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2001, 7, 1),
                        help="taşınma tarihi (YYYY-MM-DD)")
    parser.add_argument("--seed", type=int, default=42, help="aynı seed = aynı müşteriler ve adresler")
    parser.add_argument("--db", default=str(ROOT / "warehouse.duckdb"))
    args = parser.parse_args()

    as_of = datetime.combine(args.as_of, datetime.min.time())
    if not Path(args.db).exists():
        # duckdb.connect olmayan dosyayı sessizce oluşturur; boş bir dosya bırakmayalım.
        sys.exit(f"Hata: {args.db} bulunamadı. Önce `python scripts/generate_data.py` çalıştır.")
    con = duckdb.connect(args.db)

    already = con.execute(
        "SELECT count(*) FROM raw.customer_updates WHERE updated_at >= ?", [as_of]
    ).fetchone()[0]
    if already:
        # Snapshot (timestamp stratejisi) yeni versiyonu ancak updated_at İLERİ giderse açar.
        # Aynı ya da daha eski bir tarihle adres değiştirirsek snapshot bunu hiç görmez
        # ve raw ile dim_customer sessizce ayrışır. Bu yüzden devam etmiyoruz.
        con.close()
        sys.exit(
            f"Hata: {as_of:%Y-%m-%d} veya sonrasına ait {already} değişiklik zaten var. "
            "Daha ileri bir --as-of kullan (ör. --as-of 2002-03-01)."
        )

    # Snapshot sadece ÇALIŞTIĞI ANDAKİ durumu görür. Önceki simülasyonun değişiklikleri
    # henüz snapshot'a alınmadıysa ve aynı müşteri tekrar taşınırsa, aradaki adres
    # hiçbir zaman dim_customer'a girmez. Bu yüzden önce snapshot alınmasını istiyoruz.
    snapshot_exists = con.execute(
        "SELECT count(*) FROM duckdb_tables() "
        "WHERE schema_name = 'snapshots' AND table_name = 'customer_snapshot'"
    ).fetchone()[0]
    if not snapshot_exists:
        # İlk snapshot'tan önce taşırsak eski adres hiç kaydedilmez; müşterinin tüm
        # geçmişi yeni eyalete yazılır (tam da SCD2'nin önlemek istediği durum).
        con.close()
        sys.exit(
            "Hata: snapshots.customer_snapshot yok. Önce `cd analytics && dbt build` "
            "çalıştır ki müşterilerin taşınmadan önceki hali kaydedilsin."
        )
    pending = con.execute(
        """
        SELECT count(*) FROM raw.customer_updates
        WHERE updated_at > (SELECT max(updated_at) FROM snapshots.customer_snapshot)
        """
    ).fetchone()[0]
    if pending:
        con.close()
        sys.exit(
            f"Hata: önceki simülasyondan {pending} değişiklik henüz snapshot'a alınmadı. "
            "Önce `cd analytics && dbt snapshot` çalıştır."
        )

    # Web kanalında alışverişi olan, eyaleti bilinen müşterileri seç ve her birine
    # mevcut eyaletinden farklı bir eyaletteki "rastgele" bir adres ata.
    # random() yerine hash(..., seed) ile sıralıyoruz: çok iş parçacıklı DuckDB'de
    # random() tekrarlanabilir değil, hash ise aynı seed için hep aynı sonucu verir.
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE moves AS
        WITH candidates AS (
            SELECT c.c_customer_sk, c.c_current_addr_sk AS old_addr_sk, a.ca_state AS old_state
            FROM raw.customer c
            JOIN raw.customer_address a ON a.ca_address_sk = c.c_current_addr_sk
            WHERE a.ca_state IS NOT NULL
              AND c.c_customer_sk IN (SELECT DISTINCT ws_bill_customer_sk FROM raw.web_sales)
        ),
        picked AS (
            SELECT * FROM candidates ORDER BY hash(c_customer_sk, $seed), c_customer_sk LIMIT $n
        ),
        addresses AS (
            SELECT ca_address_sk, ca_state FROM raw.customer_address WHERE ca_state IS NOT NULL
        )
        SELECT p.c_customer_sk, p.old_addr_sk, p.old_state,
               a.ca_address_sk AS new_addr_sk, a.ca_state AS new_state
        FROM picked p
        JOIN LATERAL (
            SELECT ca_address_sk, ca_state FROM addresses
            WHERE ca_state <> p.old_state
            ORDER BY hash(ca_address_sk, p.c_customer_sk, $seed), ca_address_sk
            LIMIT 1
        ) a ON true
        """,
        {"n": args.n, "seed": args.seed},
    )

    con.execute(
        """
        UPDATE raw.customer AS c
        SET c_current_addr_sk = m.new_addr_sk
        FROM moves m
        WHERE c.c_customer_sk = m.c_customer_sk
        """
    )
    con.execute(
        "INSERT INTO raw.customer_updates SELECT c_customer_sk, old_addr_sk, new_addr_sk, ? FROM moves",
        [as_of],
    )

    n = con.execute("SELECT count(*) FROM moves").fetchone()[0]
    print(f"{n} müşteri {as_of:%Y-%m-%d} tarihinde taşındı. Örnekler:")
    for row in con.execute(
        "SELECT c_customer_sk, old_state, new_state FROM moves ORDER BY c_customer_sk LIMIT 5"
    ).fetchall():
        print(f"  müşteri {row[0]}: {row[1]} -> {row[2]}")
    print(
        "\nSıradaki adımlar:\n"
        "  cd analytics\n"
        "  dbt snapshot\n"
        "  dbt build --full-refresh -s dim_customer+"
    )
    con.close()


if __name__ == "__main__":
    main()
