{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='event_date',
    on_schema_change='fail'
) }}
-- Bir satır = bir olay. Kaynakta birebir tekrar eden satırlar var (30.220, ~%0,07),
-- distinct ile tekilleştiriyoruz. Kategori ve marka dim_rees_product'ta.
--
-- Incremental, güne göre: her çalıştırmada son yüklenen gün ve sonrası yeniden
-- işlenir. O günün satırları önce silinip sonra eklenir (delete+insert), böylece
-- yarım yüklenmiş bir gün tamamlanır ve tekrar oluşmaz.
select distinct
    event_at,
    event_date,
    event_type,
    product_id,
    user_id,
    session_id,
    price
from {{ ref('stg_rees__events') }}
where event_date <= date '{{ var("rees_until") }}'
{% if is_incremental() %}
  and event_date >= coalesce((select max(event_date) from {{ this }}), date '1900-01-01')
{% endif %}
