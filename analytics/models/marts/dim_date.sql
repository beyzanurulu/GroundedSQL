-- Grain: gün. date_sk = -1 "bilinmeyen tarih" üyesi (fact'te tarihi NULL olan satırlar için).
select
    date_sk,
    date,
    year,
    quarter,
    month,
    monthname(date)                                   as month_name,
    strftime(date, '%Y-%m')                           as year_month,
    year || '-Q' || quarter                           as year_quarter,
    day_of_month,
    day_of_week,
    day_name,
    week_seq,
    month_seq,
    quarter_seq,
    fiscal_year,
    is_weekend,
    is_holiday,
    same_day_last_year_sk,
    same_day_last_quarter_sk
from {{ ref('stg_date_dim') }}

union all

select
    -1, null, null, null, null, 'Unknown', 'Unknown', 'Unknown', null, null, 'Unknown',
    null, null, null, null, null, null, null, null
