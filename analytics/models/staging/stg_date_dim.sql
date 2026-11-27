-- Grain: gün.
select
    d_date_sk           as date_sk,
    d_date              as date,
    d_year              as year,
    d_qoy               as quarter,
    d_moy               as month,
    d_dom               as day_of_month,
    d_dow               as day_of_week,      -- 0 = Pazar
    d_day_name          as day_name,
    d_week_seq          as week_seq,
    d_month_seq         as month_seq,
    d_quarter_seq       as quarter_seq,
    d_quarter_name      as quarter_name,
    d_fy_year           as fiscal_year,
    d_weekend = 'Y'     as is_weekend,
    d_holiday = 'Y'     as is_holiday,
    d_same_day_ly       as same_day_last_year_sk,
    d_same_day_lq       as same_day_last_quarter_sk
from {{ source('raw', 'date_dim') }}
