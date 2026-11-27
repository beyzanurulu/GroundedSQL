select
    customer_id,          -- siparişe özel
    customer_unique_id,   -- kişi
    customer_zip_code_prefix as zip_code_prefix,
    customer_city            as city,
    customer_state           as state
from {{ source('olist', 'customers') }}
