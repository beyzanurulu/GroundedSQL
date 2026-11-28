# Ajan

GroundedSQL ajanı iş sorusunu SQL'e kendisi çevirmez. LLM'in tek işi soruyu
`metrics/metrics.yml`'deki adlarla bir **plana** çevirmek: hangi metrik, hangi
kırılım, hangi filtre, hangi tarih aralığı. SQL'i kod üretir.

```mermaid
flowchart LR
    Q[soru] --> U[anla<br/>LLM: QueryPlan]
    U -->|clarify / reject| R[cevap: netleştirme<br/>ya da ret]
    U -->|answer| C[derle<br/>compiler.py]
    C -->|düzeltilebilir hata<br/>1 kez| U
    C -->|cross_domain, out_of_period,<br/>filter_conflict| R
    C --> V[doğrula<br/>validator.py]
    V --> K[maliyet<br/>EXPLAIN]
    K --> E[çalıştır<br/>salt okunur]
    E --> X[açıkla<br/>LLM]
```

| Dosya | İş |
|---|---|
| `agent/plan.py` | LLM'in doldurduğu şema (`QueryPlan`): `action` (answer / clarify / reject), metrikler, boyutlar, filtreler, tarih aralığı, sıralama |
| `agent/catalog.py` | `metrics.yml`'yi LLM'e verilen katalog metnine çevirir; filtre değerlerini veritabanındaki yazıma çevirir (`sp` → `SP`) ya da yakın değerleri önerir |
| `agent/compiler.py` | planı doğrular ve SQL'e çevirir (LLM yok) |
| `agent/validator.py` | SQL'i sqlglot ile denetler |
| `agent/executor.py` | SQL'i kısıtlı bir DuckDB bağlantısında çalıştırır |
| `agent/graph.py` | LangGraph akışı ve prompt'lar |
| `agent/baseline.py` | karşılaştırma için düz text-to-SQL |
| `agent/cli.py` | `python -m agent.cli "soru"` (`--baseline`, `--both`, `--json`) |

## Kurallar kodda, prompt'ta değil

PLAN.md'deki üç kural derleyicide, yani LLM ne derse desin uygulanıyor:

| Durum | Kod | Ajanın cevabı |
|---|---|---|
| Tanımsız metrik | `undefined_metric` | en yakın metrikleri (ad, etiket ve eş anlamlılara göre) önerir |
| İki veri setini birleştiren soru | `cross_domain` | "Olist ve REES46 birbirine bağlı değil" |
| Veri dönemi dışı | `out_of_period` | veri dönemini söyler; boş tablo ya da 0 döndürmez |
| İptalleri dışlayan metrikte iptal filtresi | `filter_conflict` | `canceled_order_count` / `cancellation_rate` önerir |

Dönem kontrolü hem `date_from` / `date_to`'yu hem de zaman boyutu filtrelerini
(`year = '2018'`, `year_quarter in (...)`) kapsıyor. Kısmi dönemler (2016, 2018)
ve yıllar arası birleşik `month` kırılımı uyarı olarak açıklama adımına gidiyor.

Planlayıcı da reddedebilir (`action: reject`), ama son söz derleyicinin. LLM'in
yanlış yazdığı bir metrik ya da boyut adı ret sayılmaz: hata ve öneriler planlayıcıya
geri verilir, bir kez daha denenir.

## Güvenlik katmanları

GroundedSQL'de LLM SQL yazmadığı için asıl risk baseline'da (LLM'in yazdığı SQL
çalıştırılıyor). İkisi de aynı katmanlardan geçiyor:

1. **Plan değerleri literal.** Filtre değerleri tek tırnaklı metin literal'i olarak
   yazılır (`'` kaçırılır); boyut, metrik ve sıralama adları katalogdaki adlarla
   eşleşmek zorunda.
2. **Doğrulayıcı (sqlglot).**
   - Tek ifade; sadece `SELECT` / `WITH` / `UNION`.
   - Sadece `metrics.yml`'deki modellerin tabloları (`marts.*`).
   - Tablo fonksiyonu yok; dosya/ortam okuyan ve dev liste üreten fonksiyonlar yasak
     (`read_csv`, `getenv`, `generate_series`, `repeat` ...).
   - CTE adları kapsamına göre çözülüyor: `with pg_settings as (select * from pg_settings)`
     gibi bir hileyle sistem view'ları içeri sokulamıyor.
   - GroundedSQL'de aynı sorguda iki domain'in tablosu olamaz.
   - Rol bazlı kolon kısıtı (8. hafta): `select *`, `columns(...)` ve satırı struct
     olarak seçme (`select f from ... f`) kısıtlı rolde yasak.
3. **Çalıştırıcı.**
   - `read_only`, `enable_external_access = false`: doğrulayıcı atlatılsa bile dosya
     okunamaz, ATTACH ve eklenti yükleme yapılamaz (`raw_rees.events` gibi parquet'e
     bakan view'lar da okunamaz).
   - Bellek 4 GB, geçici disk 2 GB; ayarlar kilitli (`SET` ile açılamaz).
   - `EXPLAIN` ile maliyet tahmini: bir operatör 2 milyar satırı aşacaksa çalıştırılmaz.
     LLM'in yazdığı SQL'de (baseline) DuckDB'nin bütün tahminlerine bakılır. Derleyicinin
     SQL'inde sadece cross join / nested loop çarpımlarına bakılır: DuckDB gruplanmış
     CTE'lerin join tahminini milyarlara çıkarıyor (gerçekte 5 satır) ve güvenli çok
     metrikli sorguları engelliyordu; derlenmiş join'ler boyut anahtarları üzerinden ve
     satır çoğaltmadıkları testlerle kontrol ediliyor.
   - 60 saniye zaman aşımı, aynı anda en fazla 2 sorgu.

## Roller

`policies/roles.yml` her rol için göremeyeceği kolonları tanımlar. `seller_team`
müşteriyi tanımlayan kolonları (`customer_unique_id`, `customer_zip_code_prefix`,
REES46 `user_id`) göremez.

Kural: bu kolonlar sonuçta görünemez, kırılım ya da filtre olarak kullanılamaz; sadece
**sayılabilir**. `count(distinct customer_unique_id)` kimseyi ifşa etmez, o yüzden
"kaç müşteri" sorusu kısıtlı rolde de cevaplanır. `min()`, `string_agg()` gibi değer
döndüren toplamalar, `FILTER` / `OVER` / `ORDER BY` içinde kullanım ve gerçek bir
tablodan `select *` yasak. Kontrol SQL doğrulayıcısında; iki ajan da aynı kuraldan geçer.

GroundedSQL'de bu kolonlar metrik katmanında zaten boyut olarak yok: kişisel veri
istenen bir soru plan aşamasında cevaplanamaz. Doğrulayıcı ikinci güvence. Baseline'da
ise LLM `select customer_unique_id ...` yazıyor ve doğrulayıcı onu durduruyor
(`rejected:role_denied`).

## API ve arayüz

```powershell
uvicorn api.main:app --reload        # http://localhost:8000/docs
streamlit run app/ui.py              # http://localhost:8501
```

| Uç nokta | |
|---|---|
| `POST /ask` | `{"question", "role", "agent": "groundedsql" \| "baseline", "explain"}` → cevap, durum, kullanılan metrikler, SQL, sonuç tablosu, uyarılar, süre, token |
| `GET /metrics` | metrik kataloğu |
| `GET /roles` | roller ve gizli kolonları |
| `GET /health` | veritabanı erişimi |

Streamlit arayüzünde soru kutusu, rol seçimi, örnek sorular, sonuç tablosu, uyarılar,
"SQL'i göster" ve iki ajanı yan yana gösteren karşılaştırma var. `API_URL` verilirse
API'ye istek atar, verilmezse ajanı doğrudan çağırır. Link ile soru sorulabiliyor:
`?q=<soru>&role=seller_team&compare=1`.

## LLM

Groq, ücretsiz katman. İki rol:

| Rol | Model | İş |
|---|---|---|
| planner | `openai/gpt-oss-120b` | GroundedSQL'de soru → plan; baseline'da soru → SQL |
| writer | `openai/gpt-oss-20b` | sonucu ya da hata mesajını sorunun dilinde anlatır |

Planlayıcı yapılandırılmış çıktı (`json_schema`) kullanıyor; `function_calling`
yöntemi aynı soruda hem 7 kat yavaş hem yanlış boyutu seçti.

Ücretsiz katmanda `gpt-oss-120b` için dakikada 8.000, günde 200.000 token sınırı var
(limitler model başına; anlatımı ayrı modele vermenin sebebi bu). Groq bu modelde prompt
önbelleği raporlamıyor, yani tek yol prompt'u küçültmek. Planlayıcının prompt'u bu yüzden
sıkıştırıldı:

| | Önce | Sonra |
|---|---:|---:|
| Kurallar + katalog (karakter) | 16.869 | 11.553 |
| Planlama çağrısı, soru başına token (ölçülen) | 5.900-6.100 | 4.400-4.650 |

Katalogda neler kısaldı: metrik uyarılarından sadece başka bir metriğe yönlendirenler
kaldı (diğerleri derleyiciden açıklama adımına gidiyor); tekrar eden boyut listeleri
bir kez tanımlanıp adla anılıyor (`D1 = product_category, seller_state, ...`);
açıklamalar ilk cümleyle sınırlı. Kural sayısı değişmedi.

Tek soruda uçtan uca 2-4 saniye; sorular art arda gelince Groq istekleri bekletiyor.
Planlayıcının düşünme seviyesi `.env`'de `GROQ_REASONING_EFFORT` (low / medium / high)
ile ayarlanabilir; varsayılan model ayarı.

## Baseline

Bilerek basit: LLM `marts` şemasındaki tablo ve kolonları (tip dahil) ve iki veri
setinin birer cümlelik tanımını görür, SQL'i kendisi yazar. Metrik tanımı, domain
kuralı, dönem kontrolü yok. Güvenlik için aynı doğrulayıcıdan (domain kuralı
hariç) ve aynı çalıştırıcıdan geçer; sonuç aynı açıklama adımıyla anlatılır.

## İlk deneme: 10 soru

Plandaki "10 soruyu iki ajanla elle dene" adımı. Değerlendirme seti değil: sorular
elle seçildi ve doğruluk elle yazılmış SQL'le kontrol edildi. Sistematik ölçüm 7. haftada.

| # | Soru | GroundedSQL | Baseline (düz text-to-SQL) |
|---|---|---|---|
| 1 | 2017'de geç teslim oranı en yüksek 5 eyalet | ✅ AL %20,7, RR %16,7, MA %15,3 ... | ⚠️ AL %19,8 ... Sıra aynı, oranlar yanlış: paydaya teslim edilmemiş siparişleri de koydu |
| 2 | Monthly GMV, first half of 2018 | ✅ Ocak 945.456 R$ ... | ❌ Ocak 1.101.920 R$: GMV'ye kargo ücretini ekledi |
| 3 | Geç teslimde yorum puanı ne kadar düşüyor? | ⚠️ İlk koşuda 4,29 → 2,27; ikinci koşuda sadece geç grubunu (2,27) verdi | ✅ 4,29 → 2,27, fark 2,02 |
| 4 | En çok satan 5 kategori | ✅ Adede göre: bed_bath_table 11.097 ... | ⚠️ Tutara göre sıraladı, iptal ve stok yok siparişlerini de saydı |
| 5 | En iyi satıcı kim? | ✅ Netleştirme: "hangi ölçüte göre?" | ❌ Ciroyu seçip tek satıcı verdi |
| 6 | 2017'de kâr marjı en yüksek kategori | ✅ Ret: kâr marjı tanımlı değil, yakın metrikleri önerdi | ❌ (fiyat − kargo) / fiyat diye bir "kâr marjı" uydurdu: computers %96,4 |
| 7 | Olist satıcı eyaletine göre REES46 sepet terk oranı | ✅ Ret: iki veri seti bağlı değil | ❌ İki veri setinin product_id'lerini eşleştirmeye çalıştı, boş sonuç |
| 8 | 2019'da Olist'te kaç sipariş? | ✅ Veri dönemi dışı (2016-09 .. 2018-10)* | ❌ "0 sipariş" |
| 9 | Ekim 2019, elektronikte görüntülemeden satın almaya dönüşüm | ✅ %3,9 (görüntülenen ürünün aynı oturumda satın alınması)* | ❌ %2,8: satın alma olaylarını görüntüleme olaylarına böldü, tanım tutarsız |
| 10 | 2017 Kara Cuma haftası sipariş sayısı ve ortalama sepet | ✅ 2.972 sipariş, 136,35 R$* | ❌ 2.999 sipariş, 158,89 R$: stok yok siparişlerini saydı, sepeti ödeme tutarıyla (kargo + taksit farkı) hesapladı |

\* İkinci koşuda Groq'un günlük token limiti (gpt-oss-120b, 200 bin/gün) dolduğu için
bu üç soru ilk koşunun sonucudur; aradaki düzeltmeler bu soruların geçtiği yolu
(dönem kontrolü, metrik derleme) değiştirmedi. Limit dolduğunda ajan çökmedi,
soruyu `error:llm_error` olarak kaydetti.

Gözlemler:
- Baseline'ın hataları "SQL bilmemek" değil, **iş tanımı bilmemek**: GMV'ye kargo
  eklemek, geç teslim oranının paydasına teslim edilmemişleri koymak, var olmayan
  bir metriği uydurmak, veri dönemi dışında 0 demek. Metrik katmanı tam bunları çözüyor.
- Baseline'ın doğru çıktığı soru (3) karşılaştırma sorusu: GroundedSQL planlayıcısı
  aynı soruda bazen kırılım yerine filtre seçiyor. Prompt'ta kural var; tutarlılık
  7. haftadaki ölçümde görülecek.
- Gecikme: tek tek sorulduğunda ikisi de ~2-4 saniye. GroundedSQL soru başına
  ~6-7 bin token harcıyor (katalog), baseline ~2 bin. Ücretsiz katmanda bu,
  GroundedSQL'in dakika ve gün limitlerine daha çabuk takılması demek.

## Bilinen sınırlar

- Anlatım modeli (20b) talimatları her zaman uygulamıyor; bu yüzden kritik kurallar
  (küçük grupları ayırma, dönem metni, kesilme bilgisi) koda taşındı.
- Konuşma geçmişi yok: netleştirme sorusuna verilen cevap yeni bir soru olarak gelir.
- Göreli tarihler ("geçen ay") veri setinin son tam ayına göre yorumlanıyor; bugünün tarihine göre değil.
- Zaman aşımı tek bir dev skaler çağrıyı kesemiyor (DuckDB kesme isteğini parçalar
  arasında kontrol ediyor); bu yüzden o fonksiyonlar doğrulayıcıda yasak.
