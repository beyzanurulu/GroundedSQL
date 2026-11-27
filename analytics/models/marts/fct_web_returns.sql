{#
  Grain: iade × ürün (order_number, item_sk). Her satış satırı en fazla bir kez iade edilir.

  Boyut anahtarları (ürün, müşteri, kampanya, site, satış tarihi) iadenin bağlı olduğu
  SATIŞTAN gelir. Bu bilinçli bir seçim: "kategori bazında iade oranı" veya
  "2002 satışlarının iade oranı" hesaplanırken pay (iade) ve payda (ciro) aynı
  kırılımda olmalı. İadenin kendi tarihi returned_date olarak ayrıca tutulur.

  Tam tablo (incremental değil): iadeler satıştan aylar sonra gelebilir (geç gelen
  fact), satış tarihine göre incremental yüklemek iadeleri kaçırırdı.

  Not: return_amount KUPON ÖNCESİ tutardır (iade_adedi × birim satış fiyatı), yani
  net_paid ile değil sales_amount ile karşılaştırılabilir. Ham veride NULL olan
  tutarlar mümkünse bu kuralla doldurulur (is_return_amount_imputed).
#}
with returns as (
    select * from {{ ref('int_web_returns_with_sales') }}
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
    r.order_number,
    r.item_sk,
    coalesce(r.returned_date_sk, -1)  as returned_date_sk,
    rd.date                           as returned_date,
    coalesce(r.sold_date_sk, -1)      as sold_date_sk,
    sd.date                           as sold_date,
    coalesce(r.customer_sk, -1)       as customer_sk,
    coalesce(c.customer_key, '-1')    as customer_key,
    coalesce(r.promo_sk, -1)          as promo_sk,
    coalesce(r.web_site_sk, -1)       as web_site_sk,
    r.reason_sk,

    -- ölçüler
    r.return_quantity,
    r.return_amount,
    r.is_return_amount_imputed,
    r.return_tax,
    r.return_fee,
    r.return_ship_cost,
    r.refunded_cash,
    r.reversed_charge,
    r.account_credit,
    r.net_loss
from returns r
left join dates rd
    on rd.date_sk = r.returned_date_sk
left join dates sd
    on sd.date_sk = r.sold_date_sk
left join customers c
    on  c.customer_sk = r.customer_sk
    and (
        case when sd.date is null then c.is_current
             else cast(sd.date as timestamp) >= c.valid_from
              and cast(sd.date as timestamp) <  c.valid_to
        end
    )
