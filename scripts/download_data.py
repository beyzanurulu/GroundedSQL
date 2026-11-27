"""Olist ve REES46 veri setlerini Kaggle'dan indirir.

Kullanım:
    python scripts/download_data.py              # ikisi de
    python scripts/download_data.py --skip-rees  # sadece Olist (~45 MB)

kagglehub iki veri seti için de herkese açık indirmeyi destekliyor, Kaggle
token'ı gerekmez. Erişim hatası alırsan Kaggle'da Account -> "Create New Token"
ile kaggle.json oluştur ve ~/.kaggle/ içine koy.

REES46 veri setinde birden fazla ay var (toplam ~14 GB). Sadece 2019-Oct.csv
(~5,7 GB) indirilir.
"""
import argparse
import shutil
import sys
from pathlib import Path

import kagglehub

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")

OLIST = "olistbr/brazilian-ecommerce"
REES = "mkechinov/ecommerce-behavior-data-from-multi-category-store"
REES_FILE = "2019-Oct.csv"
REES_CSV_BYTES = 5_668_612_855  # açılmış tam dosya (2026-11 itibarıyla Kaggle sürümü)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--skip-rees", action="store_true")
    args = parser.parse_args()

    olist_dir = args.data_dir / "olist"
    olist_dir.mkdir(parents=True, exist_ok=True)
    cached = Path(kagglehub.dataset_download(OLIST))
    for csv in cached.glob("*.csv"):
        shutil.copy2(csv, olist_dir / csv.name)
    print(f"Olist -> {olist_dir} ({len(list(olist_dir.glob('*.csv')))} dosya)")

    if not args.skip_rees:
        rees_dir = args.data_dir / "rees46"
        rees_dir.mkdir(parents=True, exist_ok=True)
        csv = rees_dir / REES_FILE
        # Kaggle dosyayı zip olarak gönderiyor, kagglehub onu 2019-Oct.csv adıyla yazıp
        # sonra açıyor. İndirme yarıda kalırsa bu yolda yarım bir dosya kalır; boyutu
        # tam CSV'ninkinden farklıysa baştan indiriyoruz.
        complete = csv.exists() and csv.stat().st_size == REES_CSV_BYTES
        if (rees_dir / "2019-Oct.parquet").exists() or complete:
            print(f"REES46 zaten var: {rees_dir}")
        else:
            kagglehub.dataset_download(
                REES, path=REES_FILE, output_dir=str(rees_dir), force_download=csv.exists()
            )
            print(f"REES46 -> {csv}")


if __name__ == "__main__":
    main()
