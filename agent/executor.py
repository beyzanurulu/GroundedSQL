"""SQL'i salt okunur, dış erişimi kapalı bir DuckDB bağlantısında çalıştırır.

- read_only: veritabanına yazılamaz
- enable_external_access = false: dosya okuma (read_csv, 'x.parquet'), ATTACH, eklenti yükleme kapalı
- kaynak: bellek ve geçici disk sınırlı, ayarlar kilitli (sorgu içinden SET ile açılamaz)
- maliyet: EXPLAIN'deki tahmini satır sayısı eşiği aşarsa çalıştırmadan durur
- zaman aşımı: sorgu TIMEOUT_S saniyeyi geçerse kesilir (DuckDB kesme isteğini parçalar
  arasında kontrol eder; tek bir dev skaler çağrıyı kesemez, o yüzden doğrulayıcı
  generate_series / repeat gibi fonksiyonları yasaklıyor)
- eşzamanlılık: aynı anda en fazla MAX_CONCURRENT_QUERIES sorgu (ağır sorgular belleği paylaşır)
"""
import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT_S = 60
MAX_ROWS = 500
MAX_ESTIMATED_ROWS = 2_000_000_000  # bir operatörün tahmini çıktısı; cross join gibi patlamaları yakalar
MEMORY_LIMIT = os.environ.get("QUERY_MEMORY_LIMIT", "4GB")
MAX_TEMP = os.environ.get("QUERY_MAX_TEMP", "2GB")
_slots = threading.BoundedSemaphore(int(os.environ.get("MAX_CONCURRENT_QUERIES", "2")))


def warehouse_path() -> Path:
    env = os.environ.get("DUCKDB_PATH")
    if not env:
        return ROOT / "warehouse.duckdb"
    return Path(env) if Path(env).is_absolute() else (ROOT / "analytics" / env).resolve()


_lock = threading.Lock()
_con: duckdb.DuckDBPyConnection | None = None


def connection() -> duckdb.DuckDBPyConnection:
    global _con
    with _lock:
        if _con is None:
            _con = duckdb.connect(
                str(warehouse_path()),
                read_only=True,
                config={
                    "enable_external_access": False,
                    "memory_limit": MEMORY_LIMIT,
                    "max_temp_directory_size": MAX_TEMP,
                    "lock_configuration": True,
                },
            )
        return _con


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool = False
    seconds: float = 0.0
    estimated_rows: int | None = None
    notes: list[str] = field(default_factory=list)


class ExecutionError(Exception):
    pass


def estimate_cost(sql: str, strict: bool = True) -> int:
    """EXPLAIN planındaki en büyük tahmini satır sayısı. Sorgu bağlanamıyorsa hata verir.

    strict=True (LLM'in yazdığı SQL): bütün operatörlerin tahminine bakar; çoktan çoğa
    join patlamalarını da yakalar.
    strict=False (derleyicinin SQL'i): sadece cross product / nested loop join'lerin çarpım
    tahminine bakar. DuckDB gruplanmış CTE'lerin çıktısını ham satır sayısıyla tahmin ediyor;
    çok metrikli sorgularda join tahmini milyarlara çıkıp (gerçekte 5 satır) güvenli sorguyu
    engelliyordu. Derlenmiş SQL'de join'ler boyut anahtarları üzerinden; çoğalma testlerle kontrol ediliyor.
    """
    cur = connection().cursor()
    try:
        rows = cur.execute("explain (format json) " + sql).fetchall()
    except duckdb.Error as e:
        raise ExecutionError(f"Sorgu planlanamadı: {str(e).splitlines()[0][:300]}") from None
    finally:
        cur.close()
    plan = json.loads("".join(str(r[-1]) for r in rows))
    worst = 0
    worst_product = 0

    def walk(node: dict) -> int:
        # Düğümün tahmini çıktısı. DuckDB cross product / nested loop join'de tahmin
        # vermiyor; o durumda çocukların çarpımını alıyoruz (en kötü durum).
        nonlocal worst, worst_product
        children = [walk(c) for c in node.get("children", [])]
        raw = str(node.get("extra_info", {}).get("Estimated Cardinality", "")).lstrip("~")
        if raw.isdigit():
            est = int(raw)
        elif node.get("name", "") in ("CROSS_PRODUCT", "NESTED_LOOP_JOIN", "BLOCKWISE_NL_JOIN", "PIECEWISE_MERGE_JOIN"):
            est = 1
            for c in children:
                est *= max(c, 1)
            worst_product = max(worst_product, est)
        else:
            est = max(children, default=0)
        worst = max(worst, est)
        return est

    for root in plan if isinstance(plan, list) else [plan]:
        walk(root)
    return worst if strict else worst_product


def run_query(sql: str, max_rows: int = MAX_ROWS, timeout_s: int = TIMEOUT_S, strict_cost: bool = True) -> QueryResult:
    estimated = estimate_cost(sql, strict=strict_cost)
    if estimated > MAX_ESTIMATED_ROWS:
        raise ExecutionError(f"Sorgu çok pahalı görünüyor (tahmini {estimated:,} satır); çalıştırılmadı.")

    with _slots:  # bekleme süresi zaman aşımına sayılmasın diye zamanlayıcı slot alındıktan sonra başlar
        cur = connection().cursor()
        timer = threading.Timer(timeout_s, cur.interrupt)
        started = time.perf_counter()
        timer.start()
        try:
            rel = cur.execute(sql)
            columns = [d[0] for d in rel.description]
            rows = rel.fetchmany(max_rows + 1)
        except duckdb.InterruptException:
            raise ExecutionError(f"Sorgu {timeout_s} saniyede bitmedi, durduruldu.") from None
        except duckdb.Error as e:
            raise ExecutionError(f"Sorgu hatası: {str(e).splitlines()[0][:300]}") from None
        finally:
            timer.cancel()
        cur.close()
    truncated = len(rows) > max_rows
    return QueryResult(
        columns=columns,
        rows=rows[:max_rows],
        truncated=truncated,
        seconds=round(time.perf_counter() - started, 3),
        estimated_rows=estimated,
    )


def to_records(result: QueryResult, limit: int = 50) -> str:
    """Sonucu LLM'e verilecek kısa JSON'a çevirir."""
    def clean(v):
        if isinstance(v, float):
            return round(v, 6)
        if hasattr(v, "isoformat"):
            return v.isoformat()
        if v is None or isinstance(v, (int, str, bool)):
            return v
        return float(v) if hasattr(v, "__float__") else str(v)

    records = [dict(zip(result.columns, map(clean, r))) for r in result.rows[:limit]]
    return json.dumps(records, ensure_ascii=False)
