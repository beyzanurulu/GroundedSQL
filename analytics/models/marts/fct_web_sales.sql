{#
  Grain: sipariş × ürün (order_number, item_sk). Web kanalındaki her satış satırı.

  Incremental: her çalıştırmada sadece tablodaki en son satış tarihinden SONRAKİ
  satışlar eklenir. Satır bazında NULL olan tarih/müşteri, int_web_sales'te aynı
  siparişin diğer satırlarından doldurulur.

  Dikkat: customer_key, satış tarihinde geçerli olan müşteri versiyonudur (SCD2).
  Geçmiş tarihli bir müşteri değişikliği (simulate_changes.py --as-of) sonrası eski
  satırların customer_key'i eskir -> `dbt build --full-refresh -s dim_customer+`
  (dim_customer'ı ve ona bağlı iki fact'i birlikte yeniden kurar).
  tests/assert_fact_customer_version_point_in_time.sql bu durumu yakalar.

  Bilinmeyen boyut değerleri -1 (customer_key için '-1') ile gösterilir; böylece
  relationships testleri geçer ve join'lerde satır kaybolmaz.
#}
{{
    config(
        materialized='incremental',
        unique_key=['order_number', 'item_sk'],
        on_schema_change='fail',
    )
}}

with sales as (
    select * from {{ ref('int_web_sales') }}
    {% if is_incremental() %}
    where sold_date_sk > (select max(sold_date_sk) from {{ this }})
    {% endif %}
),

dates as (
    select date_sk, date from {{ ref('dim_date') }} where date_sk <> -1
),

customers as (
    select customer_key, customer_sk, valid_from, valid_to, is_current
    from {{ ref('dim_customer') }}
    where customer_sk <> -1
)

select
    -- anahtarlar
    s.order_number,
    s.item_sk,
    coalesce(s.sold_date_sk, -1)      as sold_date_sk,
    d.date                            as sold_date,
    coalesce(s.customer_sk, -1)       as customer_sk,
    coalesce(c.customer_key, '-1')    as customer_key,
    coalesce(s.promo_sk, -1)          as promo_sk,
    coalesce(s.web_site_sk, -1)       as web_site_sk,
    s.is_first_order,

    -- ölçüler
    s.quantity,
    s.list_price,
    s.sales_price,
    s.list_amount,
    s.discount_amount,
    s.sales_amount,
    s.coupon_amount,
    s.net_paid,
    s.tax_amount,
    s.ship_cost,
    s.wholesale_cost_amount,
    s.net_profit
from sales s
left join dates d
    on d.date_sk = s.sold_date_sk
left join customers c
    on  c.customer_sk = s.customer_sk
    and (
        -- satış tarihi biliniyorsa o tarihteki versiyon, bilinmiyorsa güncel versiyon
        case when d.date is null then c.is_current
             else cast(d.date as timestamp) >= c.valid_from
              and cast(d.date as timestamp) <  c.valid_to
        end
    )
