# Mülakat hazırlığı

Bu projeyi anlatmak ve projenin verisinde canlı SQL çalışmak için notlar.
Bütün sorgular `sql/interview.sql` içinde ve tam warehouse'ta çalıştırıldı;
tablolardaki sayılar o çıktılardan.

## 1. Proje anlatımı (2 dakika)

**Problem.** "LLM'e şemayı ver, SQL yazsın" yaklaşımında hata çoğu zaman SQL'de
değil, iş tanımında oluyor. GMV'ye kargo ekleniyor, geç teslim oranının paydasına
teslim edilmemiş siparişler giriyor, tanımlı olmayan bir "kâr marjı" uyduruluyor,
veri dönemi dışındaki bir yıl için "0 sipariş" deniyor. Sorgu çalışıyor ve sayı
makul görünüyor, ama sayı yanlış.

**Neden metrik katmanı.** Tanımı bir kez, kodda yazıyorum (`metrics.yml`: ifade,
filtre, izinli boyutlar, eş anlamlılar, veri uyarıları). LLM SQL yazmıyor. Yalnızca
metriği, kırılımı ve filtreyi seçiyor; SQL'i derleyici üretiyor. Tanımsız metrik,
iki veri setini birleştiren soru ve veri dönemi dışı soru kodda yakalanıyor, prompt'a
bırakılmıyor. Aynı tanımlar Metabase dashboard'unu da besliyor, yani dashboard'daki
sayı ile ajanın cevabı aynı SQL'den geliyor.

**Sonuç (rakamla).**
- Elle seçilmiş 10 soruda GroundedSQL 9 soruda doğru davrandı, düz text-to-SQL
  1 soruda (2 soruda kısmen).
- Değerlendirme seti 107 soru ve 9 kategoriden oluşuyor (tanımsız metrik, iki veri
  seti, dönem dışı, rol...). Puanlama SQL metnine değil sonuç tablosuna bakıyor.
- Tam karşılaştırma `eval/report.md`'de *(koşu sürüyor; bittiğinde buraya rakam gelecek)*.

**Zorluklar.**
1. **Gerçek veri kirli.** REES46'da olay kimliği yok ve 30 bin birebir tekrar var.
   Satın almaların yarısı sepetsiz. Sepet takibi günden güne değişiyor (sepet/satın
   alma oranı 0,8 ile 1,5 arasında). Bunları veriden bulup metrik tanımına uyarı
   olarak koydum.
2. **Fan-out.** Sipariş seviyesindeki metrikler (geç teslim, puan) kategori
   kırılımında satır seviyesine iniyor. Ortalama satır üzerinden alınırsa 3 ürünlü
   bir sipariş 3 kez sayılıyor. Çözüm: (sipariş, değer) çiftlerini tekilleştirip
   ortalama almak. Bir test her metriği her izinli boyutla derleyip çalıştırıyor ve
   toplanabilir metriklerde kırılımların toplamının genel toplama eşit olduğunu
   kontrol ediyor.
3. **Ücretsiz LLM limitleri** (günde 200 bin token). Katalog prompt'unu 6 bin
   token'dan 4,5 bine indirdim. Değerlendirmeyi önbellekli ve günlere bölünebilir
   yaptım.
4. **Güvenlik.** Baseline LLM'in yazdığı SQL'i çalıştırıyor. Doğrulayıcı (sqlglot)
   tek SELECT'e ve izinli tablolara izin veriyor. CTE ile sistem view'larına
   kaçmayı, `generate_series` / `repeat` ile bellek patlatmayı ve rol kısıtını
   `struct` / `columns()` ile atlatmayı yakalıyor. Çalıştırıcı salt okunur, dosya
   erişimi kapalı; maliyet, zaman ve bellek sınırı var.

**Sık gelen takip soruları.**
- *"LLM metrik katalogda yoksa ne yapıyor?"* Planlayıcı yanlış adla gelirse
  derleyici `undefined_metric` döner. Ajan bir kez daha dener; yine yoksa en yakın
  metrikleri önererek reddeder.
- *"Neden dbt Semantic Layer / Cube değil?"* Öğrenmek ve kontrol için kendim yazdım
  (join, fan-out, dönem kontrolü). Üretimde hazır bir semantik katman seçerdim; bkz.
  README'deki "Neleri farklı yapardım".
- *"Değerlendirme yanlı mı?"* Soruları katalogu bilen kişi yazdı, bu bir yanlılık
  riski. Bunu azaltmak için cevaplanamayan sorular (tanımsız metrik, dönem dışı,
  iki veri seti) ayrı kategorilerde. Puan SQL metnine değil sonuca bakıyor ve
  baseline aynı sorularla ölçülüyor.

## 2. Kavramlar, tek cümleyle

| Kavram | Tek cümle | Bu projede |
|---|---|---|
| Grain | Bir fact tablosunda bir satırın neyi temsil ettiği; her şey ondan sonra gelir. | `fct_orders` = sipariş, `fct_order_items` = sipariş × ürün adedi, `fct_events` = olay |
| Fact / dimension | Fact ölçülen olayları ve sayıları tutar; dimension o olayı tanımlayan bağlamı (kim, ne, nerede, ne zaman). | `fct_order_items` + `dim_customer`, `dim_seller`, `dim_product`, `dim_date` |
| Star schema | Bir fact'in etrafında, birbirine değil yalnızca fact'e bağlı dimension'lar. | Olist modeli |
| SCD Type 1 / 2 | Type 1 eski değerin üzerine yazar; Type 2 her değişiklikte geçerlilik aralığı olan yeni bir satır açar. | `dim_customer`: 252 kişide 259 gerçek adres değişikliği; Type 1 olsaydı 43 sipariş yanlış eyalete yazılırdı |
| Incremental model | Her çalıştırmada tabloyu baştan kurmak yerine yalnızca yeni veya değişen dilimi işlemek. | `fct_events`: `event_date` ile delete+insert; aynı gün tekrar işlenince çift kayıt olmuyor |
| Idempotent | Aynı işi iki kez çalıştırmak bir kez çalıştırmakla aynı sonucu verir. | incremental delete+insert, `load_raw.py` |
| Fan-out | Bir-çok join'den sonra üst seviyedeki değerin satır sayısı kadar çoğalması. | Sipariş puanı ürün satırlarında; tekilleştirerek ortalama |
| Semantik / metrik katmanı | İş tanımlarının (ifade, filtre, izinli boyut) tek bir yerde yazılıp her araca oradan dağıtılması. | `metrics.yml` → derleyici, dashboard, testler |
| Accumulating snapshot | Bir sürecin her adımının tarihini aynı satırda tutan fact. | `fct_orders`: onay, kargo, teslim ve tahmini teslim tarihleri |

## 3. Canlı SQL

### 3.1 Window: aylık GMV, aylık değişim, kümülatif

`lag()` bir önceki satıra bakar; `sum() over (order by ...)` koşan toplam verir.

```sql
with monthly as (
    select date_trunc('month', order_date)::date as ay, sum(price) as gmv
    from marts.fct_order_items
    where order_status not in ('canceled', 'unavailable')
      and order_date between '2017-01-01' and '2018-08-31'
    group by 1
)
select ay, round(gmv) as gmv,
       round(100 * (gmv / lag(gmv) over (order by ay) - 1), 1) as aylik_degisim_yuzde,
       round(sum(gmv) over (order by ay)) as kumulatif_gmv
from monthly order by ay;
```

| ay | gmv | değişim % | kümülatif |
|---|---:|---:|---:|
| 2017-10 | 660.180 | 6,2 | 4.362.446 |
| 2017-11 | 1.003.862 | **52,1** | 5.366.308 |
| 2017-12 | 742.184 | -26,1 | 6.108.492 |
| ... | | | |
| 2018-08 | 848.860 | -3,3 | 13.449.530 |

Söylenecek şey: Kasım 2017'deki +%52 Kara Cuma etkisi. 2018 düz seyrediyor.
Sorunun tuzağı da şu: verinin dışındaki aylar (2016, 2018-09 sonrası) birkaç sipariş
içeriyor ve büyüme oranını anlamsızlaştırıyor. Bu yüzden önce dönem filtrelenmeli.

### 3.2 Grup içi ilk N: QUALIFY

```sql
select c.customer_state as eyalet, p.product_category as kategori,
       round(sum(f.price)) as gmv,
       rank() over (partition by c.customer_state order by sum(f.price) desc) as sira
from marts.fct_order_items f
join marts.dim_customer c using (customer_key)
join marts.dim_product p using (product_id)
where f.order_status not in ('canceled', 'unavailable')
  and c.customer_state in ('SP', 'RJ', 'MG')
group by 1, 2
qualify sira <= 3
order by eyalet, sira;
```

SP'de bed_bath_table, RJ'de watches_gifts, MG'de health_beauty birinci.
`QUALIFY` olmayan veritabanlarında aynı sonuç alt sorgu ve `where sira <= 3` ile
alınır. Beraberlik sorulursa `rank` ile `row_number` farkı anlatılmalı.

### 3.3 CTE zinciri: 90 günde tekrar sipariş (kohort)

```sql
with orders as (
    select customer_unique_id, purchased_at,
           row_number() over (partition by customer_unique_id order by purchased_at) as n
    from marts.fct_orders where not is_canceled
),
firsts as (
    select o1.customer_unique_id,
           date_trunc('quarter', o1.purchased_at)::date as kohort,
           o2.purchased_at - o1.purchased_at <= interval 90 day as tekrar_90g
    from orders o1
    left join orders o2 on o2.customer_unique_id = o1.customer_unique_id and o2.n = 2
    where o1.n = 1 and o1.purchased_at between '2017-01-01' and '2018-05-31'
)
select kohort, count(*) as musteri,
       round(100 * avg(coalesce(tekrar_90g, false)::int), 2) as tekrar_90g_yuzde
from firsts group by kohort order by kohort;
```

| kohort | müşteri | 90 günde tekrar % |
|---|---:|---:|
| 2017 Ç1 | 5.100 | 2,47 |
| 2017 Ç3 | 12.142 | 2,78 |
| 2018 Ç2 | 13.172 | 1,69 |

Tuzaklar:
- Kişi `customer_unique_id` ile sayılmalı. `customer_id` her siparişte yeni üretiliyor;
  onunla sayılırsa tekrar oranı sıfır çıkar.
- Son kohortlar sağdan sansürlü: 90 günü görebilmek için Haziran 2018 sonrası alınmadı.
- `left join` sonrası NULL değeri "tekrar etmedi" anlamına geliyor; `coalesce` gerekli.

### 3.4 Gaps & islands: art arda aktif gün serileri

Hile şu: ardışık günlerde `gün - row_number()` sabit kalır, yani aynı "adayı" verir.

```sql
with active_days as (
    select distinct user_id, session_date as gun from marts.fct_sessions where user_id is not null
),
islands as (
    select user_id, gun,
           gun - cast(row_number() over (partition by user_id order by gun) as integer) as ada
    from active_days
),
longest as (
    select user_id, max(n) as en_uzun_seri
    from (select user_id, ada, count(*) as n from islands group by all)
    group by user_id
)
select en_uzun_seri, count(*) as kullanici
from longest group by 1 order by 1;
```

REES46'da (Ekim 2019, 3 milyon kullanıcı) kullanıcıların %81,8'i hiçbir zaman
iki gün üst üste gelmemiş. %0,3'ü 7 gün ya da daha uzun bir seri yapmış.
Aynı kalıp "satıcının art arda satış yaptığı aylar" veya "stoksuz kalınan
dönemler" gibi sorulara da uygulanır.

### 3.5 Huni: bağımsız adımlar ve sıralı adımlar

```sql
with product_steps as (
    select session_id, product_id,
           min(event_at) filter (where event_type = 'view')     as first_view,
           min(event_at) filter (where event_type = 'cart')     as first_cart,
           min(event_at) filter (where event_type = 'purchase') as first_purchase
    from marts.fct_events
    where event_date between '2019-10-01' and '2019-10-07' and session_id is not null
    group by all
),
sessions as (
    select session_id,
           bool_or(first_cart is not null)     as carted,
           bool_or(first_purchase is not null) as purchased,
           bool_or(first_purchase > first_cart and first_cart > first_view) as ordered_purchase
    from product_steps group by session_id
)
select count(*) as oturum,
       round(100 * avg(carted::int), 2)    as sepet_yuzde,
       round(100 * avg(purchased::int), 2) as satin_alma_yuzde,
       round(100 * avg(coalesce(ordered_purchase, false)::int), 2) as sirali_satin_alma_yuzde
from sessions;
```

| oturum | sepet % | satın alma % | sıralı satın alma % |
|---:|---:|---:|---:|
| 1.877.365 | 5,87 | 6,83 | 2,90 |

Burada söylenmesi gereken: satın alma oranı sepet oranından yüksek. Huni "katı"
tanımlanırsa (görüntüle → sepet → satın al, aynı ürün, sırayla) dönüşüm yarıdan
fazla düşüyor. Sebep sepet olaylarının bir kısmının hiç kaydedilmemesi. Bu yüzden
projede huni adımları sıralı değil, bağımsız bayraklarla tanımlı ve sepet metriklerinde
uyarı var. Mülakatta "hangi tanımı seçerdin ve neden" sorusu, sorgunun kendisinden
daha önemli.

### 3.6 Medyan ve yüzdelik

```sql
select c.customer_state as eyalet, count(*) as teslim_edilen,
       round(avg(o.delivery_days), 1) as ortalama,
       quantile_cont(o.delivery_days, 0.5) as medyan,
       round(quantile_cont(o.delivery_days, 0.9), 1) as p90
from marts.fct_orders o join marts.dim_customer c using (customer_key)
where o.is_delivered
group by all having count(*) >= 300
order by medyan desc, p90 desc limit 5;
```

AL, PA, MA, CE ve SE eyaletlerinde medyan 18-22 gün, p90 34-39 gün. Ortalamanın
medyandan yüksek olması dağılımın sağa çarpık olduğunu gösteriyor: az sayıda çok geç
teslim ortalamayı yukarı çekiyor. `having` ile küçük eyaletleri dışarıda bırakmak
gerekiyor; ajan da az veriye dayanan grupları ayrıca işaretliyor.

### 3.7 Geç teslim ve yorum puanı

| teslim | sipariş | ortalama puan | 1-2 puan % |
|---|---:|---:|---:|
| zamanında | 89.443 | 4,29 | 9,3 |
| geç | 6.381 | 2,27 | 62,4 |

## 4. Model tasarlama vakası: "Trendyol Go için sipariş modeli kur"

Hızlı market / yemek teslimatı: dakikalar içinde teslim, karanlık depo (dark store),
kurye ve stok kritik. Önce soru sormak gerekiyor, sonra grain'e karar verilir.

**Önce sorulacaklar.**
- Hangi kararlar verilecek? Söz verilen sürede teslim, sepet büyüklüğü, stoksuzluk,
  kurye verimliliği, bölge bazında talep.
- Sipariş sonradan değişebiliyor mu (ürün çıkarma, ikame, kısmi iade)? Değişiyorsa
  sipariş satırı ile "teslim edilen satır" ayrı tutulmalı.
- Bir siparişi birden fazla kurye taşıyabiliyor mu, bir kurye aynı anda birden fazla
  sipariş taşıyabiliyor mu (batching)?
- Gerçek zamanlı ihtiyaç var mı (operasyon ekranı), yoksa günlük rapor yeterli mi?

**Fact'ler (grain'iyle).**

| Fact | Grain | Ölçüler |
|---|---|---|
| `fct_orders` (accumulating snapshot) | sipariş | oluşturma, onay, toplama başlangıcı/bitişi, kuryeye teslim, teslim zaman damgaları; söz verilen süre; tutarlar; durum |
| `fct_order_lines` | sipariş × ürün | istenen adet, teslim edilen adet, ikame edilen ürün, fiyat, indirim |
| `fct_order_status_events` | sipariş × durum değişikliği | olay zamanı, önceki/sonraki durum (accumulating snapshot bunun özetidir; ham olay saklanmalı) |
| `fct_courier_trips` | kurye × tur | tur içindeki siparişler, mesafe, süre, bekleme |
| `fct_stock_daily` (periodic snapshot) | depo × ürün × gün | gün sonu stok, stoksuz kalınan dakika |

**Dimension'lar.**
- `dim_customer`: adres SCD2. Teslim adresi siparişte ayrıca saklanır, çünkü
  "sipariş anındaki bölge" ile "müşterinin bugünkü adresi" farklı sorular.
- `dim_store` (dark store / restoran): bölge, açılış tarihi, kapasite. Hizmet alanı
  değişebileceği için SCD2.
- `dim_product`: kategori, marka. Fiyat dimension'da değil, satırda tutulur.
- `dim_courier`: araç tipi, çalışma modeli (tam zamanlı / serbest).
- `dim_date` ve `dim_time` (saat ve dakika dilimi; hızlı teslimatta gün yetmez).

**Metrikler ve tuzakları.**
- *Zamanında teslim oranı.* Pay: söz verilen sürede teslim edilenler. Payda: teslim
  edilenler; iptaller ayrı bir metrikte sayılır. Olist'teki aynı hata burada da
  yapılmamalı: teslim edilmeyenler paydaya girmemeli.
- *Teslim süresi.* Ortalama yerine p50/p90 kullanılmalı. Süre adımlara bölünmeli
  (onay, toplama, bekleme, yol) ki gecikmenin nerede olduğu görülsün.
- *Sepet tutarı.* İkame ve kısmi iade sonrası "teslim edilen tutar" ile "sipariş
  tutarı" ayrı tutulmalı.
- *Stoksuzluk.* "Sipariş anında stokta yoktu" (kayıp satış) ve "toplama sırasında
  bulunamadı" (ikame/çıkarma) ayrı olaylar.
- *Kurye verimliliği.* Saat başına teslim sayısı hesaplanırken batching yüzünden
  sipariş grain'i ile kurye turu grain'i karıştırılmamalı (fan-out).

**Incremental.** Durum olayları append-only: olay zamanına göre incremental ve geç
gelen olaylar için birkaç günlük geri bakma penceresi. Sipariş snapshot'ı son N
günde değişen siparişler için yeniden hesaplanır (merge).

## 5. Projeden anlatılabilecek bulgular

- Geç teslim edilen siparişlerin ortalama puanı 4,29'dan 2,27'ye düşüyor. Geç
  siparişlerin %62'si 1-2 puan alıyor; zamanında teslim edilenlerde bu oran %9.
- Kuzeydoğu eyaletlerinde (AL, PA, MA, CE) medyan teslim süresi 18-22 gün;
  SP'de ortalama 9 gün.
- Olist'te 90 günde ikinci sipariş verenlerin oranı %2-3. Müşterilerin %97'si
  yalnızca bir sipariş vermiş; bu bir pazaryeri için büyüme değil edinme hikâyesi.
- Kasım 2017'de GMV bir önceki aya göre %52 arttı (Kara Cuma).
- REES46'da kullanıcıların %82'si hiç iki gün üst üste gelmemiş. Sepet olayları
  eksik kaydedildiği için katı tanımlı huninin dönüşümü bağımsız tanımlının yarısından az.
