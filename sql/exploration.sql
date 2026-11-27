-- =====================================================================
-- 1. Hafta – Keşif sorguları (ham "raw" şeması üzerinde)
-- DBeaver'da imleci bir sorgunun içine koyup Ctrl+Enter ile çalıştır.
-- Komut satırından: python scripts/run_sql.py sql/exploration.sql
--
-- Not: "ciro" burada ws_net_paid (kupon sonrası, vergi/kargo hariç).
-- Not: 2003 sadece 1-2 Ocak'ı içeriyor; yıllık karşılaştırmalarda dikkat.
-- =====================================================================

-- name: 01_aylik_ciro
-- Aylık ciro ve sipariş sayısı.
select
    d.d_year                              as yil,
    d.d_moy                               as ay,
    count(distinct s.ws_order_number)     as siparis,
    sum(s.ws_net_paid)                    as ciro
from raw.web_sales s
join raw.date_dim d on d.d_date_sk = s.ws_sold_date_sk
group by 1, 2
order by 1, 2;

-- name: 02_kategori_cirosu
-- Kategorilere göre ciro ve toplam içindeki pay. En çok satan kategori en üstte.
select
    coalesce(i.i_category, 'Unknown')     as kategori,
    sum(s.ws_net_paid)                    as ciro,
    round(100 * sum(s.ws_net_paid) / sum(sum(s.ws_net_paid)) over (), 2) as pay_yuzde
from raw.web_sales s
join raw.item i on i.i_item_sk = s.ws_item_sk
group by 1
order by ciro desc;

-- name: 03_kategori_iade_orani
-- Kategori bazında iade oranı. Pay ve payda aynı tabanda: return_amt kupon öncesi
-- olduğu için payda da kupon öncesi brüt satış (ws_ext_sales_price).
with sales as (
    select coalesce(i.i_category, 'Unknown') as kategori, sum(s.ws_ext_sales_price) as brut_satis
    from raw.web_sales s
    join raw.item i on i.i_item_sk = s.ws_item_sk
    group by 1
),
returns as (
    select coalesce(i.i_category, 'Unknown') as kategori, sum(r.wr_return_amt) as iade
    from raw.web_returns r
    join raw.item i on i.i_item_sk = r.wr_item_sk
    group by 1
)
select
    s.kategori,
    s.brut_satis,
    r.iade,
    round(100 * r.iade / nullif(s.brut_satis, 0), 2) as iade_orani_yuzde
from sales s
left join returns r using (kategori)
order by iade_orani_yuzde desc;

-- name: 04_en_degerli_musteriler
-- Toplam harcamaya göre ilk 10 müşteri.
select
    c.c_customer_sk                       as musteri_sk,
    c.c_first_name || ' ' || c.c_last_name as ad_soyad,
    count(distinct s.ws_order_number)     as siparis,
    sum(s.ws_net_paid)                    as toplam_harcama
from raw.web_sales s
join raw.customer c on c.c_customer_sk = s.ws_bill_customer_sk
group by 1, 2
order by toplam_harcama desc
limit 10;

-- name: 05_yillik_ortalama_sepet
-- Yıllık sipariş sayısı ve ortalama sepet tutarı (sipariş başına ciro).
select
    d.d_year                                                  as yil,
    count(distinct s.ws_order_number)                         as siparis,
    sum(s.ws_net_paid)                                        as ciro,
    round(sum(s.ws_net_paid) / count(distinct s.ws_order_number), 2) as ort_sepet
from raw.web_sales s
join raw.date_dim d on d.d_date_sk = s.ws_sold_date_sk
group by 1
order by 1;

-- name: 06_eyalet_cirosu
-- Müşterinin (güncel) adresindeki eyalete göre ilk 10 eyalet.
-- Not: raw.customer sadece GÜNCEL adresi tutar; müşteri taşındıysa geçmiş siparişler
-- yanlış eyalete yazılır. dim_customer'ı SCD2 yapmamızın sebebi bu.
select
    coalesce(a.ca_state, 'Unknown')       as eyalet,
    count(distinct s.ws_order_number)     as siparis,
    sum(s.ws_net_paid)                    as ciro
from raw.web_sales s
join raw.customer c          on c.c_customer_sk = s.ws_bill_customer_sk
join raw.customer_address a  on a.ca_address_sk = c.c_current_addr_sk
group by 1
order by ciro desc
limit 10;

-- name: 07_hafta_sonu_etkisi
-- Hafta sonu ve hafta içi günlük ortalama ciro.
select
    case d.d_weekend when 'Y' then 'hafta sonu' else 'hafta içi' end as gun_tipi,
    count(distinct d.d_date)                             as gun_sayisi,
    sum(s.ws_net_paid)                                   as ciro,
    round(sum(s.ws_net_paid) / count(distinct d.d_date), 2) as gunluk_ort_ciro
from raw.web_sales s
join raw.date_dim d on d.d_date_sk = s.ws_sold_date_sk
group by 1;

-- name: 08_kupon_kullanimi
-- Kuponlu satış satırlarının payı ve kuponun ciroya etkisi.
select
    count(*)                                                       as satir,
    count(*) filter (where s.ws_coupon_amt > 0)                    as kuponlu_satir,
    round(100.0 * count(*) filter (where s.ws_coupon_amt > 0) / count(*), 2) as kuponlu_satir_yuzde,
    sum(s.ws_ext_sales_price)                                      as brut_satis,
    sum(s.ws_coupon_amt)                                           as kupon_toplami,
    sum(s.ws_net_paid)                                             as ciro
from raw.web_sales s;

-- name: 09_zararina_satis
-- Kategori bazında zararına satılan (net_profit < 0) satırların oranı.
select
    coalesce(i.i_category, 'Unknown')                                     as kategori,
    count(*)                                                              as satir,
    round(100.0 * count(*) filter (where s.ws_net_profit < 0) / count(*), 2) as zararina_yuzde,
    sum(s.ws_net_profit)                                                  as toplam_kar
from raw.web_sales s
join raw.item i on i.i_item_sk = s.ws_item_sk
group by 1
order by zararina_yuzde desc;

-- name: 10_aylik_yeni_musteri
-- Web kanalında ilk siparişini o ay veren müşteri sayısı (2001).
with ilk_siparis as (
    select s.ws_bill_customer_sk as musteri_sk, min(d.d_date) as ilk_tarih
    from raw.web_sales s
    join raw.date_dim d on d.d_date_sk = s.ws_sold_date_sk
    where s.ws_bill_customer_sk is not null
    group by 1
)
select
    strftime(ilk_tarih, '%Y-%m') as ay,
    count(*)                     as yeni_musteri
from ilk_siparis
where year(ilk_tarih) = 2001
group by 1
order by 1;
