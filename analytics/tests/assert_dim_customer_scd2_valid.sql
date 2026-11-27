-- SCD2 bütünlüğü (dim_customer):
--   1) Her müşterinin TAM OLARAK bir güncel versiyonu var.
--   2) Versiyonlar boşluksuz ve çakışmasız: bir versiyonun valid_to'su bir sonrakinin valid_from'u.
--   3) valid_from < valid_to.
with versions as (
    select
        customer_sk,
        customer_key,
        valid_from,
        valid_to,
        is_current,
        lead(valid_from) over (partition by customer_sk order by valid_from) as next_valid_from
    from {{ ref('dim_customer') }}
),

current_counts as (
    select customer_sk, count(*) filter (where is_current) as n_current
    from versions
    group by customer_sk
)

select 'current_count' as problem, customer_sk, null as customer_key
from current_counts
where n_current <> 1

union all

select 'gap_or_overlap', customer_sk, customer_key
from versions
where next_valid_from is not null and next_valid_from <> valid_to

union all

select 'empty_interval', customer_sk, customer_key
from versions
where valid_from >= valid_to
