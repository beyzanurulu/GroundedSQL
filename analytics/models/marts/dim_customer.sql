-- Grain: müşteri VERSİYONU (SCD Type 2). Bir müşteri taşındığında yeni satır açılır.
--
--   customer_key : versiyonun anahtarı (fact'ler buna bağlanır)
--   customer_sk  : müşterinin kalıcı anahtarı (tüm versiyonlarda aynı)
--   [valid_from, valid_to) : versiyonun geçerli olduğu aralık (yarı açık)
--
-- İlk versiyonun valid_from'u 1900-01-01'e çekilir: bir müşterinin ilk kaydından önceki
-- satışları da (veri 1998'de başlıyor) bir versiyona bağlanabilsin.
with snapshot as (
    select
        *,
        row_number() over (partition by customer_sk order by dbt_valid_from) as version_number
    from {{ ref('customer_snapshot') }}
)

select
    dbt_scd_id                                          as customer_key,
    customer_sk,
    customer_id,
    salutation,
    first_name,
    last_name,
    email,
    is_preferred,
    birth_year,
    birth_country,
    address_sk,
    street,
    city,
    county,
    coalesce(state, 'Unknown')                          as state,
    zip,
    country,
    case when version_number = 1 then timestamp '1900-01-01'
         else dbt_valid_from end                        as valid_from,
    coalesce(dbt_valid_to, timestamp '9999-12-31')      as valid_to,
    dbt_valid_to is null                                as is_current,
    version_number
from snapshot

union all

select
    '-1', -1, 'Unknown', null, null, null, null, null, null, null, null, null, null, null,
    'Unknown', null, null, timestamp '1900-01-01', timestamp '9999-12-31', true, 1
