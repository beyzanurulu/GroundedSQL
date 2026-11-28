# CI, Docker ve yayın

## CI (GitHub Actions)

`.github/workflows/ci.yml`, üç iş:

| İş | Ne zaman | Ne yapar |
|---|---|---|
| `test` | her push ve PR | Olist'i indirir (Kaggle, token'sız, önbellekli), REES46 yerine `tests/fixtures/rees_sample.csv`'yi (3.000 oturum, 12.741 olay, bütün Ekim) yükler, `dbt build` (98 düğüm) ve `pytest` (LLM'siz) |
| `docker` | her push ve PR | `test`'in kurduğu küçük veritabanını demo veritabanı yapıp imajı derler; API ve arayüz konteynerlerini başlatıp sağlık kontrollerini yapar |
| `eval` | elle (`workflow_dispatch`) | değerlendirmenin 20 sorusu (`eval/ci_ids.txt`), sadece GroundedSQL; doğruluk %90'ın altındaysa başarısız |

`eval` neden her push'ta değil: 20 soru ~90 bin token, Groq ücretsiz katmanında günlük
200 bin. Çalıştırmak için depoda Settings → Secrets → Actions → `GROQ_API_KEY`
ekle, sonra Actions → CI → Run workflow.

Örnek veri neden oturum bazında seçildi: olaylar rastgele seçilseydi oturumlar
bölünür, huni metrikleri (dönüşüm, sepet terki) anlamsızlaşırdı. Satın alma içeren
oturumlar bilerek fazla (400 / 3.000) ki küçük örnekte de dönüşüm sıfır olmasın.

Yerelde CI'ın aynısı:

```powershell
$env:DUCKDB_PATH = "$PWD\ci.duckdb"
python scripts/load_raw.py --rees-csv tests/fixtures/rees_sample.csv
cd analytics; dbt build; cd ..
pytest -q
```

## Docker

Tek imaj, iki komut: `ui` (Streamlit) ve `api` (FastAPI). Çalışma zamanı bağımlılıkları
`requirements-app.txt`'te (dbt, kagglehub, pytest yok).

```powershell
python scripts/build_demo_db.py          # demo/warehouse.duckdb (~260 MB)
docker build -t groundedsql .
docker run -p 8501:8501 -e GROQ_API_KEY=... groundedsql        # http://localhost:8501
docker run -p 8000:8000 -e GROQ_API_KEY=... groundedsql api    # http://localhost:8000/docs
```

Demo veritabanı: Olist'in tamamı + REES46'nın 1-3 Ekim 2019'u (3,6 M olay). Tam
warehouse 3,7 GB; ücretsiz barındırma için fazla. `demo/metrics_overrides.yml`
REES46'nın veri dönemini 1-3 Ekim'e daraltır; böylece "20 Ekim" sorusu boş sonuç
değil "veri dönemi dışı" cevabı alır.

Konteyner ayarları (Dockerfile): bellek 300 MB, geçici disk 500 MB, aynı anda tek sorgu
(Render ücretsiz katmanı 512 MB RAM); `app` kullanıcısıyla çalışır.

## Yayın (Render)

`render.yaml` iki ücretsiz web servisi tanımlar (aynı imaj): `groundedsql-ui` ve
`groundedsql-api`. Adımlar:

1. `python scripts/build_demo_db.py` ile `demo/warehouse.duckdb`'yi üret ve indirilebilir
   bir yere koy, ör. GitHub'da Releases → yeni release → dosyayı ekle.
2. Render → New → Blueprint → bu depo.
3. İki servis için de ortam değişkenleri: `GROQ_API_KEY` ve `DEMO_DB_URL` (1. adımdaki
   dosyanın adresi). Render ortam değişkenlerini Docker derlemesine build argümanı olarak
   verir; Dockerfile veritabanını derleme sırasında indirir.

Ücretsiz katmanda servis 15 dakika boşta kalınca uyur; ilk istek ~1 dakika sürer.
