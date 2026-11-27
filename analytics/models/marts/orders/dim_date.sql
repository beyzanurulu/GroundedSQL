-- Bir satır = bir gün. Olist (2016-09 .. 2018-10) ve REES46 (2019-10) dönemlerini kapsar.
-- Takvim ortak ama iki veri seti birbirine bağlanmıyor; bkz. docs/model.md.
select
    cast(d as date)                     as date,
    year(d)                             as year,
    quarter(d)                          as quarter,
    month(d)                            as month,
    monthname(d)                        as month_name,
    strftime(d, '%Y-%m')                as year_month,
    year(d) || '-Q' || quarter(d)       as year_quarter,
    cast(date_trunc('week', d) as date) as week_start,      -- pazartesi
    isodow(d)                           as day_of_week,     -- 1 = pazartesi
    dayname(d)                          as day_name,
    isodow(d) in (6, 7)                 as is_weekend
from generate_series(timestamp '2016-01-01', timestamp '2019-12-31', interval 1 day) t(d)
