-- Grain: sipariş × ürün. Sadece yeniden adlandırma; iş mantığı yok.
select
    ws_order_number          as order_number,
    ws_item_sk               as item_sk,
    ws_sold_date_sk          as sold_date_sk,
    ws_sold_time_sk          as sold_time_sk,
    ws_ship_date_sk          as ship_date_sk,
    ws_bill_customer_sk      as customer_sk,
    ws_bill_addr_sk          as bill_addr_sk,
    ws_ship_customer_sk      as ship_customer_sk,
    ws_ship_addr_sk          as ship_addr_sk,
    ws_web_site_sk           as web_site_sk,
    ws_web_page_sk           as web_page_sk,
    ws_promo_sk              as promo_sk,
    ws_ship_mode_sk          as ship_mode_sk,
    ws_warehouse_sk          as warehouse_sk,

    ws_quantity              as quantity,
    ws_list_price            as list_price,          -- birim liste fiyatı
    ws_sales_price           as sales_price,         -- birim satış fiyatı (ürün indirimi sonrası)
    ws_wholesale_cost        as wholesale_cost,      -- birim maliyet

    ws_ext_list_price        as list_amount,         -- adet × liste fiyatı
    ws_ext_discount_amt      as discount_amount,     -- liste fiyatından yapılan indirim toplamı
    ws_ext_sales_price       as sales_amount,        -- adet × satış fiyatı (kupon öncesi, brüt)
    ws_coupon_amt            as coupon_amount,       -- kupon indirimi
    ws_net_paid              as net_paid,            -- sales_amount - coupon_amount (vergi/kargo hariç)
    ws_ext_tax               as tax_amount,
    ws_ext_ship_cost         as ship_cost,
    ws_net_paid_inc_tax      as net_paid_inc_tax,
    ws_net_paid_inc_ship     as net_paid_inc_ship,
    ws_net_paid_inc_ship_tax as net_paid_inc_ship_tax,
    ws_ext_wholesale_cost    as wholesale_cost_amount,
    ws_net_profit            as net_profit           -- net_paid - toplam maliyet (negatif olabilir)
from {{ source('raw', 'web_sales') }}
