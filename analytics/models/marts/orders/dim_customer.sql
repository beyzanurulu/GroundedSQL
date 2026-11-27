-- SCD Type 2: bir satır = müşterinin bir adres versiyonu.
-- Versiyonlar gerçek sipariş geçmişinden geliyor (int_olist__customer_versions).
--
-- Geçerlilik aralığı yarı açık: [valid_from, valid_to).
-- - valid_from: versiyonun ilk siparişi. İlk versiyonda 1900-01-01, çünkü
--   müşterinin ilk siparişinden önce de bu adreste olduğunu varsayıyoruz.
-- - valid_to: bir sonraki versiyonun valid_from'u, güncel versiyonda 9999-12-31.
with versions as (
    select
        customer_key,
        customer_unique_id,
        version_number,
        any_value(zip_code_prefix) as customer_zip_code_prefix,
        any_value(city)            as customer_city,
        any_value(state)           as customer_state,
        min(purchased_at)          as first_order_at,
        count(*)                   as order_count
    from {{ ref('int_olist__customer_versions') }}
    group by all
)

select
    customer_key,
    customer_unique_id,
    version_number,
    customer_zip_code_prefix,
    customer_city,
    customer_state,
    first_order_at,
    order_count,
    case when version_number = 1 then timestamp '1900-01-01' else first_order_at end as valid_from,
    coalesce(
        lead(first_order_at) over (partition by customer_unique_id order by version_number),
        timestamp '9999-12-31'
    ) as valid_to,
    version_number = max(version_number) over (partition by customer_unique_id) as is_current
from versions
