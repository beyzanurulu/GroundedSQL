-- Mülakat pratiği: bu projenin verisinde canlı SQL soruları.
-- Çalıştırmak: python scripts/run_sql.py sql/interview.sql [ad_filtresi]
-- Sonuçlar ve açıklamalar: docs/interview.md

-- name: 01_window_aylik_gmv
-- 1) Window function: aylık GMV, bir önceki aya göre değişim ve kümülatif toplam.
--    Sadece sürekli veri dönemi (2017-01 .. 2018-08); dışındaki aylar birkaç sipariş.
with monthly as (
    select date_trunc('month', order_date)::date as ay,
           sum(price) as gmv
    from marts.fct_order_items
    where order_status not in ('canceled', 'unavailable')
      and order_date between '2017-01-01' and '2018-08-31'
    group by 1
)
select ay,
       round(gmv) as gmv,
       round(100 * (gmv / lag(gmv) over (order by ay) - 1), 1) as aylik_degisim_yuzde,
       round(sum(gmv) over (order by ay)) as kumulatif_gmv
from monthly
order by ay;

-- name: 02_qualify_eyalet_top3
-- 2) Window + QUALIFY: her eyalette GMV'si en yüksek 3 kategori (SP, RJ, MG).
select c.customer_state as eyalet,
       p.product_category as kategori,
       round(sum(f.price)) as gmv,
       rank() over (partition by c.customer_state order by sum(f.price) desc) as sira
from marts.fct_order_items f
join marts.dim_customer c using (customer_key)
join marts.dim_product p using (product_id)
where f.order_status not in ('canceled', 'unavailable')
  and c.customer_state in ('SP', 'RJ', 'MG')
group by 1, 2   -- DuckDB'de QUALIFY ile GROUP BY ALL birlikte kullanılamıyor
qualify sira <= 3
order by eyalet, sira;

-- name: 03_cte_tekrar_kohort
-- 3) CTE zinciri: ilk siparişten sonra 90 gün içinde ikinci sipariş veren müşteri oranı,
--    ilk siparişin ayına göre (kohort). Kişi = customer_unique_id, customer_id değil.
with orders as (
    select customer_unique_id, purchased_at,
           row_number() over (partition by customer_unique_id order by purchased_at) as n
    from marts.fct_orders
    where not is_canceled
),
firsts as (
    select o1.customer_unique_id,
           date_trunc('quarter', o1.purchased_at)::date as kohort,
           o2.purchased_at - o1.purchased_at <= interval 90 day as tekrar_90g
    from orders o1
    left join orders o2 on o2.customer_unique_id = o1.customer_unique_id and o2.n = 2
    where o1.n = 1
      and o1.purchased_at between '2017-01-01' and '2018-05-31'   -- 90 günü görebildiğimiz kohortlar
)
select kohort,
       count(*) as musteri,
       round(100 * avg(coalesce(tekrar_90g, false)::int), 2) as tekrar_90g_yuzde
from firsts
group by kohort
order by kohort;

-- name: 04_gaps_islands_seri
-- 4) Gaps & islands: REES46'da kullanıcıların art arda aktif olduğu gün serileri.
--    Gün - satır numarası sabit kalıyorsa günler ardışık (aynı "ada").
with active_days as (
    select distinct user_id, session_date as gun
    from marts.fct_sessions
    where user_id is not null
),
islands as (
    select user_id, gun,
           gun - cast(row_number() over (partition by user_id order by gun) as integer) as ada
    from active_days
),
streaks as (
    select user_id, ada, count(*) as gun_sayisi
    from islands
    group by user_id, ada
),
longest as (
    select user_id, max(gun_sayisi) as en_uzun_seri
    from streaks
    group by user_id
)
select case when en_uzun_seri >= 7 then '7+' else en_uzun_seri::varchar end as en_uzun_seri_gun,
       count(*) as kullanici,
       round(100 * count(*) / sum(count(*)) over (), 2) as yuzde
from longest
group by 1
order by min(en_uzun_seri);

-- name: 05_huni_bagimsiz_sirali
-- 5) Huni: oturum bazında görüntüle -> sepete ekle -> satın al, iki tanımla.
--    "Bağımsız": adımı oturumda yaşadı mı. "Sıralı": aynı üründe sepet görüntülemeden sonra,
--    satın alma sepetten sonra. REES46'da satın almaların yarısı sepetsiz olduğu için fark büyük.
with product_steps as (
    select session_id, product_id,
           min(event_at) filter (where event_type = 'view')     as first_view,
           min(event_at) filter (where event_type = 'cart')     as first_cart,
           min(event_at) filter (where event_type = 'purchase') as first_purchase
    from marts.fct_events
    where event_date between '2019-10-01' and '2019-10-07'
      and session_id is not null
    group by all
),
sessions as (
    select session_id,
           bool_or(first_view is not null)     as viewed,
           bool_or(first_cart is not null)     as carted,
           bool_or(first_purchase is not null) as purchased,
           bool_or(first_cart > first_view)    as carted_after_view,
           bool_or(first_purchase > first_cart and first_cart > first_view) as ordered_purchase
    from product_steps
    group by session_id
)
select count(*) as oturum,
       round(100 * avg(carted::int), 2)            as sepet_yuzde,
       round(100 * avg(purchased::int), 2)         as satin_alma_yuzde,
       round(100 * avg(coalesce(carted_after_view, false)::int), 2) as sirali_sepet_yuzde,
       round(100 * avg(coalesce(ordered_purchase, false)::int), 2)  as sirali_satin_alma_yuzde
from sessions;

-- name: 06_medyan_teslim
-- 6) Medyan ve yüzdelik: eyalet bazında teslim süresi (gün), en yavaş 5 eyalet.
select c.customer_state as eyalet,
       count(*) as teslim_edilen,
       round(avg(o.delivery_days), 1) as ortalama,
       quantile_cont(o.delivery_days, 0.5) as medyan,
       round(quantile_cont(o.delivery_days, 0.9), 1) as p90
from marts.fct_orders o
join marts.dim_customer c using (customer_key)
where o.is_delivered
group by all
having count(*) >= 300
order by medyan desc, p90 desc
limit 5;

-- name: 07_gec_teslim_puan
-- 7) Geç teslimin yorum puanına etkisi (README'deki bulgu).
select delivery_status,
       count(*) as siparis,
       round(avg(review_score), 2) as ort_puan,
       round(100 * avg((review_score <= 2)::int), 1) as puan_1_2_yuzde
from marts.fct_orders
where has_review and delivery_status in ('on_time', 'late')
group by all
order by delivery_status desc;
