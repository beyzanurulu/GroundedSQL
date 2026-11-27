-- fct_events, yüklenen günler için ham verideki tekil olay sayısına eşit olmalı:
-- tekrar eden satırlar düşmüş, başka satır kaybolmamış.
with loaded as (
    select min(event_date) as d0, max(event_date) as d1, count(*) as n from {{ ref('fct_events') }}
),
raw as (
    select count(*) as n from (
        select distinct event_at, event_type, product_id, user_id, session_id, price
        from {{ ref('stg_rees__events') }}, loaded
        where event_date between loaded.d0 and loaded.d1
    )
)
select loaded.n as fct_rows, raw.n as raw_distinct_rows
from loaded, raw
where loaded.n <> raw.n
