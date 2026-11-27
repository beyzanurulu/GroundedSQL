-- Grain: müşteri. updated_at, snapshot'ın (SCD2) değişikliği algılaması için kullanılır:
-- hiç değişmemiş müşteriler için sabit bir başlangıç tarihi, taşınanlar için son taşınma tarihi.
with updates as (
    select c_customer_sk, max(updated_at) as updated_at
    from {{ source('raw', 'customer_updates') }}
    group by c_customer_sk
)

select
    c.c_customer_sk          as customer_sk,
    c.c_customer_id          as customer_id,
    c.c_current_addr_sk      as current_addr_sk,
    c.c_salutation           as salutation,
    c.c_first_name           as first_name,
    c.c_last_name            as last_name,
    c.c_email_address        as email,
    c.c_login                as login,
    case c.c_preferred_cust_flag when 'Y' then true when 'N' then false end as is_preferred,
    c.c_birth_year           as birth_year,
    c.c_birth_month          as birth_month,
    c.c_birth_day            as birth_day,
    c.c_birth_country        as birth_country,
    c.c_first_sales_date_sk  as first_sales_date_sk,
    c.c_first_shipto_date_sk as first_shipto_date_sk,
    coalesce(u.updated_at, timestamp '1900-01-01') as updated_at
from {{ source('raw', 'customer') }} c
left join updates u on u.c_customer_sk = c.c_customer_sk
