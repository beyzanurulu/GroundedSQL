-- Olist ve REES46 üzerinde keşif sorguları (marts katmanı).
-- Çalıştırma: python scripts/run_sql.py sql/exploration.sql [ad_filtresi]

-- name: 01_aylik_gmv
-- Aylık GMV (kargo hariç ürün tutarı) ve sipariş sayısı. 2016'da sadece Ekim dolu (324 sipariş); 2018-09 sonrası neredeyse boş.
select d.year_month,
       count(distinct f.order_id) as siparis,
       sum(f.price)               as gmv
from marts.fct_order_items f
join marts.dim_date d on d.date = f.order_date
where f.order_status not in ('canceled', 'unavailable')
group by 1
order by 1;

-- name: 02_kategori_gmv
select p.product_category,
       sum(f.price)                                        as gmv,
       count(*)                                            as adet,
       round(100.0 * sum(f.price) / sum(sum(f.price)) over (), 2) as gmv_payi
from marts.fct_order_items f
join marts.dim_product p using (product_id)
where f.order_status not in ('canceled', 'unavailable')
group by 1
order by gmv desc
limit 15;

-- name: 03_eyalet_gec_teslim
-- Teslim edilmiş siparişlerde müşteri eyaletine göre geç teslim oranı.
select c.customer_state,
       count(*)                                     as teslim_edilen,
       round(100 * avg(f.is_late::int), 2)          as gec_teslim_yuzde,
       round(avg(f.delivery_days), 1)               as ort_teslim_gunu
from marts.fct_orders f
join marts.dim_customer c using (customer_key)
where f.is_delivered
group by 1
having count(*) >= 500
order by gec_teslim_yuzde desc;

-- name: 04_gec_teslim_ve_puan
-- Geç teslim yorum puanını ne kadar düşürüyor?
select case when is_late then 'geç' else 'zamanında' end as teslim,
       count(*)                       as siparis,
       round(avg(review_score), 2)    as ort_puan,
       round(100 * avg((review_score <= 2)::int), 1) as dusuk_puan_yuzde
from marts.fct_orders
where is_delivered and has_review
group by 1;

-- name: 05_iptal_orani
select d.year_quarter,
       count(*)                                   as siparis,
       round(100 * avg(f.is_canceled::int), 2)    as iptal_yuzde,
       round(100 * avg((f.order_status = 'unavailable')::int), 2) as stok_yok_yuzde
from marts.fct_orders f
join marts.dim_date d on d.date = f.order_date
group by 1
order by 1;

-- name: 06_tekrar_eden_musteri
-- Müşterilerin çoğu tek sipariş veriyor.
select siparis_sayisi, count(*) as kisi
from (select customer_unique_id, count(*) as siparis_sayisi from marts.fct_orders group by 1)
group by 1
order by 1;

-- name: 07_satici_yogunlugu
-- GMV'nin ne kadarı en büyük satıcılardan geliyor?
with s as (
    select seller_id, sum(price) as gmv
    from marts.fct_order_items
    where order_status not in ('canceled', 'unavailable')
    group by 1
)
select count(*) as satici,
       round(100 * sum(gmv) filter (where rn <= 100) / sum(gmv), 1) as ilk_100_satici_payi
from (select *, row_number() over (order by gmv desc) as rn from s);

-- name: 08_odeme_yontemi
select primary_payment_type, count(*) as siparis,
       round(avg(payment_amount), 2) as ort_odeme,
       round(avg(max_installments), 1) as ort_taksit
from marts.fct_orders
where payment_amount is not null
group by 1
order by 2 desc;

-- name: 09_rees_gunluk_huni
-- REES46: günlük oturum hunisi.
select session_date,
       count(*)                                  as oturum,
       round(100 * avg(has_cart::int), 2)        as sepet_yuzde,
       round(100 * avg(has_purchase::int), 2)    as satin_alma_yuzde
from marts.fct_sessions
group by 1
order by 1;

-- name: 10_rees_kategori_donusum
-- Görüntülenen ürünlerin aynı oturumda satın alınma oranı, üst kategoriye göre.
select p.category,
       count(*) filter (where sp.has_view)                         as goruntulenen,
       round(100 * avg(sp.has_purchase::int) filter (where sp.has_view), 2) as goruntuleme_satin_alma_yuzde
from marts.fct_session_products sp
join marts.dim_rees_product p using (product_id)
group by 1
order by goruntulenen desc;
