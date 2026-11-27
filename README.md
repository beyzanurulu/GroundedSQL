# GroundedSQL

İş sorularını ham tablolar yerine **tanımlı metriklere** dayanarak SQL'e çeviren
bir LLM ajanı. LLM SQL'i kendisi yazmaz, sadece hangi metriğin, hangi kırılımın
ve hangi filtrenin gerektiğini seçer. SQL'i kod, metrik tanımından üretir. Bu
sayede "ciro" her soruda aynı şekilde hesaplanır.

> **Durum:** Veri üretimi, boyutsal model ve dbt katmanı (1-3. hafta) tamam.
> Metrik katmanı, ajan ve değerlendirme sırada (bkz. [Yol haritası](#yol-haritası)).

## Hızlı başlangıç

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python scripts/generate_data.py 1   # TPC-DS sf=1 -> warehouse.duckdb (~20 sn)

cd analytics
dbt build                           # 17 model + 1 snapshot + 73 test
dbt docs generate
dbt docs serve                      # model dokümantasyonu (tarayıcıda açılır)
```

macOS/Linux'ta (ya da Git Bash'te) aktivasyon satırı farklı:
`source .venv/bin/activate` (Git Bash'te `source .venv/Scripts/activate`).
Diğer komutlar aynı.

`warehouse.duckdb` dosyasını DBeaver ile de açabilirsin. Ama DuckDB dosyayı
kilitler, bu yüzden `dbt` çalıştırmadan önce DBeaver bağlantısını kapat.

## Proje yapısı

```
scripts/        generate_data.py (TPC-DS), simulate_changes.py (SCD2 demosu), run_sql.py
sql/            exploration.sql: ham veri üzerinde 10 keşif sorgusu
analytics/      dbt projesi: staging -> intermediate -> marts, snapshots, testler
docs/           data_dictionary.md (grain, ilişkiler, veri tuzakları), model.md (model tasarımı)
metrics/        metrics.yml (4. hafta)
agent/ api/ app/ eval/ policies/ tests/   (5-8. hafta)
```

## Veri

TPC-DS'in web kanalı, yani e-ticarete en yakın kısım: `web_sales`, `web_returns`,
`customer`, `customer_address`, `item`, `date_dim`, `promotion`, `web_site`.
sf=1'de 720 bin satış satırı, 60 bin sipariş ve 72 bin iade var. Satışlar
1998-01-02 ile 2003-01-02 arasında (2003 sadece 2 gün, yani son tam yıl 2002).
İadeler 2003-12-21'e kadar uzanıyor.

Grain'ler, tablo ilişkileri ve veride bulduğum tuzaklar
[docs/data_dictionary.md](docs/data_dictionary.md) dosyasında. Tuzaklardan bazıları:
iade tutarının kupon öncesi olması, yabancı anahtarlardaki kasıtlı NULL'lar,
`item` tablosunun zaten SCD2 olması.

## Model tasarımı

Kimball star schema. Ayrıntılar ve ER diyagramı [docs/model.md](docs/model.md) içinde.

| Tablo | Grain | Not |
|---|---|---|
| `fct_web_sales` | sipariş × ürün | ciro, adet, indirim, kupon, kâr. Incremental |
| `fct_web_returns` | iade × ürün | iade tutarı ve adedi. Boyutları satıştan devralır |
| `dim_customer` | müşteri versiyonu (SCD2) | adres değişince yeni satır açılır |
| `dim_item` | ürün versiyonu | kategori, sınıf, marka |
| `dim_date` | gün | yıl, çeyrek, ay, hafta sonu |
| `dim_promotion` | kampanya | kanal, amaç |
| `dim_web_site` | site versiyonu | site |

Temel kararlar:
- **Grain sipariş × ürün.** Ham verideki en ince seviye bu. Sipariş bazlı metrikler
  `count(distinct order_number)` ile hesaplanıyor. Bazı satırlarda NULL kalan
  sipariş tarihi ve müşterisi, siparişin diğer satırlarından dolduruluyor. Böylece
  yıl ya da eyalet bazında sipariş sayıları toplamda tam 60.000 ediyor.
- **İadeler ayrı bir fact, ama boyutları satıştan devralıyor.** Böylece "kategori
  bazında iade oranı" hesaplanırken pay ve payda aynı kırılımda kalıyor. Ayrıca
  geç gelen iadeler incremental satış tablosunu bozmuyor.
- **Bilinmeyen üye (-1).** TPC-DS anahtarlarındaki NULL'lar inner join'de satır
  kaybettirmesin diye. Fact ile ham veri birebir mutabık, bunu bir test kontrol ediyor.
- **`dim_customer` SCD2.** Müşteri taşındığında geçmiş siparişleri eski eyalette kalmalı.

### SCD2 nasıl çalışıyor?

TPC-DS verisi statik, yani müşteriler hiç taşınmıyor. Değişikliği kendimiz simüle
ediyoruz:

```powershell
# proje kökünden; dbt build en az bir kez çalışmış olmalı
python scripts/simulate_changes.py --n 300 --as-of 2001-07-01   # 300 müşteriyi başka eyalete taşı
cd analytics
dbt snapshot                                                     # değişikliği yakala
cd ..
python scripts/simulate_changes.py --n 100 --as-of 2002-03-01   # aynı seed: ilk 100'ünü tekrar taşı
cd analytics
dbt snapshot
dbt build --full-refresh -s dim_customer+                        # dim_customer + iki fact'i yeniden kur
```

Script üç hatalı kullanımı engelliyor: ilk snapshot alınmadan taşıma yapmak,
iki simülasyon arasında snapshot almayı unutmak ve tarihi geriye almak. Üçü de
ara durumların sessizce kaybolmasına yol açardı.

Snapshot `timestamp` stratejisini kullanıyor. Taşınma tarihi (`--as-of`)
`valid_from` olarak yazılıyor, dbt'nin çalıştığı an değil. Bu yüzden 1998–2003
arasındaki satışlar, satış anındaki adrese bağlanabiliyor.

```sql
select c.version_number as versiyon, c.state as eyalet,
       c.valid_from::date as gecerli_baslangic, c.valid_to::date as gecerli_bitis,
       count(f.order_number) as satis_satiri, sum(f.net_paid) as ciro
from marts.dim_customer c
left join marts.fct_web_sales f on f.customer_key = c.customer_key
where c.customer_sk = 68905
group by all
order by versiyon;
```

| versiyon | eyalet | gecerli_baslangic | gecerli_bitis | satis_satiri | ciro |
|---:|---|---|---|---:|---:|
| 1 | IA | 1900-01-01 | 2001-07-01 | 9 | 24.556,48 |
| 2 | TN | 2001-07-01 | 2002-03-01 | 10 | 20.727,49 |
| 3 | TX | 2002-03-01 | 9999-12-31 | 9 | 20.028,16 |

Aynı müşteri üç farklı eyalette görünüyor ve her sipariş, verildiği tarihteki
eyalete yazılıyor. `dim_customer` Type 1 olsaydı, yani sadece güncel adresi
tutsaydı, bu simülasyonda **236 müşterinin 3.584 satış satırı (8,28 milyon ciro)**
geriye dönük olarak yanlış eyalete yazılırdı.

## Testler

`dbt build` 73 veri testi çalıştırıyor. sf=1 ve sf=0.01'de hepsi geçiyor.
- Tüm anahtarlarda `unique` ve `not_null`.
- Fact grain'i için bileşik benzersizlik testi.
- Fact'lerdeki boyut anahtarları için `relationships`.
- İş kuralları:
  - ciro negatif olamaz;
  - iade, satışını aşamaz;
  - fact ile ham veri mutabık olmalı;
  - iade join'i satır kaybettirmemeli;
  - her siparişin tek tarihi ve tek müşterisi olmalı.
- SCD2 kontrolleri:
  - versiyon aralıklarında boşluk ya da çakışma olmamalı;
  - snapshot'taki her versiyon `dim_customer`'a ulaşmalı;
  - fact'lerdeki `customer_key`, satış tarihinde geçerli olan versiyon olmalı.
    Bu sonuncusu, geçmiş tarihli bir taşınmadan sonra `--full-refresh` unutulursa
    hata veriyor. Bunu kasıtlı olarak bozup denedim, test yakaladı.

Ayrıntılı liste [docs/model.md](docs/model.md#testler) içinde.

## Yol haritası

- [x] 1. hafta: veri üretimi, grain'ler, ilişkiler, keşif sorguları
- [x] 2. hafta: boyutsal model tasarımı
- [x] 3. hafta: dbt modelleri, incremental fact, SCD2 snapshot, testler
- [ ] 4. hafta: metrik katmanı (`metrics.yml`) ve dashboard
- [ ] 5. hafta: LangGraph ajanı (anla → netleştir → derle → doğrula → çalıştır → açıkla) ve baseline text-to-SQL
- [ ] 6. hafta: değerlendirme seti (~100 soru) ve karşılaştırma tablosu
- [ ] 7. hafta: rol bazlı kolon kısıtları ve FastAPI + Streamlit demo
- [ ] 8. hafta: CI (GitHub Actions), Docker, canlı demo
