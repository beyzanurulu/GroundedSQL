-- dim_customer, snapshot'taki her versiyonu (+ bilinmeyen üye satırını) içermeli.
-- `dbt snapshot` sonrası dim_customer yeniden kurulmazsa yeni versiyonlar marts'a
-- hiç ulaşmaz; bu test o durumu yakalar.
with counts as (
    select
        (select count(*) from {{ ref('customer_snapshot') }})                    as snapshot_rows,
        (select count(*) from {{ ref('dim_customer') }} where customer_key <> '-1') as dim_rows
)
select * from counts where snapshot_rows <> dim_rows
