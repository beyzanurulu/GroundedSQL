-- fct_order_items ham veriyle satır sayısı ve tutar olarak birebir tutmalı.
with raw as (
    select count(*) as n, sum(cast(price as decimal(12, 2))) as price
    from {{ source('olist', 'order_items') }}
),
fct as (
    select count(*) as n, sum(price) as price from {{ ref('fct_order_items') }}
)
select * from raw, fct where raw.n <> fct.n or raw.price <> fct.price
