-- Grain: iade × ürün. Bir satış satırı en fazla bir kez iade ediliyor.
select
    wr_order_number          as order_number,
    wr_item_sk               as item_sk,
    wr_returned_date_sk      as returned_date_sk,
    wr_returned_time_sk      as returned_time_sk,
    wr_returning_customer_sk as returning_customer_sk,
    wr_refunded_customer_sk  as refunded_customer_sk,
    wr_returning_addr_sk     as returning_addr_sk,
    wr_web_page_sk           as web_page_sk,
    wr_reason_sk             as reason_sk,

    wr_return_quantity       as return_quantity,
    wr_return_amt            as return_amount,       -- iade_adedi × satış fiyatı (kupon ÖNCESİ)
    wr_return_tax            as return_tax,
    wr_return_amt_inc_tax    as return_amount_inc_tax,
    wr_fee                   as return_fee,
    wr_return_ship_cost      as return_ship_cost,
    wr_refunded_cash         as refunded_cash,
    wr_reversed_charge       as reversed_charge,
    wr_account_credit        as account_credit,
    wr_net_loss              as net_loss
from {{ source('raw', 'web_returns') }}
