-- Fact tablo ham veriyle mutabık olmalı: satır sayısı ve toplam ciro aynı.
-- (Boyut join'leri satır çoğaltır ya da kaybettirirse bu test yakalar.)
with raw as (
    select count(*) as n, sum(ws_net_paid) as net_paid
    from {{ source('raw', 'web_sales') }}
),
fct as (
    select count(*) as n, sum(net_paid) as net_paid
    from {{ ref('fct_web_sales') }}
)
select raw.n as raw_rows, fct.n as fact_rows, raw.net_paid as raw_net_paid, fct.net_paid as fact_net_paid
from raw, fct
where raw.n <> fct.n
   or abs(coalesce(raw.net_paid, 0) - coalesce(fct.net_paid, 0)) > 0.01
