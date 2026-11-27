-- Grain: iade × ürün (web_returns ile aynı).
--
-- Her iadeyi ait olduğu satış satırına bağlar. Böylece fct_web_returns, satışla aynı
-- boyut anahtarlarını (satış tarihi, ürün, müşteri, kampanya, site) taşır ve
-- "iade oranı" gibi metrikler satışla AYNI kırılımlarda hesaplanabilir.
-- (Profil: her iadenin eşleşen bir satışı var, inner join satır kaybettirmez;
--  bunu tests/assert_no_returns_dropped.sql kontrol ediyor.)
--
-- return_amount: ham veride iadelerin ~%4,5'inde NULL. Bilinen her satırda
-- return_amount = return_quantity × sales_price kuralı istisnasız tuttuğu için,
-- adet ve fiyat biliniyorsa tutarı bu kuralla dolduruyoruz (is_return_amount_imputed).
select
    r.order_number,
    r.item_sk,
    r.returned_date_sk,
    r.reason_sk,
    r.returning_customer_sk,

    -- satış tarafından gelen boyut anahtarları (int_web_sales'te sipariş bazında doldurulmuş)
    s.sold_date_sk,
    s.customer_sk,
    s.promo_sk,
    s.web_site_sk,

    -- iade ölçüleri
    r.return_quantity,
    coalesce(r.return_amount, r.return_quantity * s.sales_price) as return_amount,
    r.return_amount is null
        and r.return_quantity is not null
        and s.sales_price is not null                           as is_return_amount_imputed,
    r.return_tax,
    r.return_fee,
    r.return_ship_cost,
    r.refunded_cash,
    r.reversed_charge,
    r.account_credit,
    r.net_loss,

    -- tutarlılık testleri için satış ölçüleri
    s.quantity      as sold_quantity,
    s.sales_amount  as sold_sales_amount
from {{ ref('stg_web_returns') }} r
join {{ ref('int_web_sales') }} s
    on  s.order_number = r.order_number
    and s.item_sk      = r.item_sk
