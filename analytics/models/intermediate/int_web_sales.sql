-- Grain: sipariş × ürün (stg_web_sales ile aynı).
--
-- 1) Sipariş seviyesindeki anahtarları doldurur.
--    Ham veride her siparişin tek bir satış tarihi ve tek bir müşterisi var, ama TPC-DS
--    bazı SATIRLARDA bunları NULL bırakmış (188 siparişte tarih, 167'sinde müşteri).
--    Bu satırlar doğrudan -1'e çevrilirse sipariş iki tarihe/iki müşteriye bölünür ve
--    "yıl bazında sipariş sayısı" toplamı 60.000 yerine 60.188 çıkar. Bu yüzden önce
--    aynı siparişin diğer satırlarından dolduruyoruz. Kampanya ve site satır seviyesinde
--    (aynı siparişte farklı olabiliyor), onlara dokunmuyoruz.
--
-- 2) is_first_order: satır, müşterinin web kanalındaki İLK siparişine mi ait?
--    "Yeni müşteri" metriği bunun üzerinden sayılır. (Ham c_first_sales_date_sk web
--    satışlarıyla tutarsız, kullanılmamalı. Bkz. docs/data_dictionary.md.)
with filled as (
    select
        * replace (
            coalesce(sold_date_sk, max(sold_date_sk) over w) as sold_date_sk,
            coalesce(sold_time_sk, max(sold_time_sk) over w) as sold_time_sk,
            coalesce(customer_sk,  max(customer_sk)  over w) as customer_sk,
            coalesce(bill_addr_sk, max(bill_addr_sk) over w) as bill_addr_sk
        )
    from {{ ref('stg_web_sales') }}
    window w as (partition by order_number)
)

select
    *,
    customer_sk is not null
    and order_number = first_value(order_number) over (
        partition by customer_sk
        order by sold_date_sk asc nulls last, order_number
    ) as is_first_order
from filled
