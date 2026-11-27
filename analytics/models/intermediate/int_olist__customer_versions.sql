-- Her sipariş (customer_id) için müşterinin o andaki adres versiyonu.
--
-- Olist'te customer_id siparişe özel, kişiyi customer_unique_id tanımlıyor ve
-- her sipariş kaydı sipariş anındaki adresi taşıyor. Kişinin siparişlerini
-- tarihe göre sıralayıp adres (posta kodu, şehir, eyalet) bir öncekinden farklı
-- olduğunda yeni versiyon açıyoruz. Bu, simülasyon değil gerçek adres geçmişi.
--
-- A -> B -> A şeklinde eski adrese dönüş de yeni versiyon sayılır (3 kişi).
with customer_orders as (
    select
        c.customer_id,
        c.customer_unique_id,
        c.zip_code_prefix,
        c.city,
        c.state,
        o.order_id,
        o.purchased_at
    from {{ ref('stg_olist__customers') }} c
    join {{ ref('stg_olist__orders') }} o using (customer_id)
),

flagged as (
    select
        *,
        (zip_code_prefix, city, state)
            is distinct from lag((zip_code_prefix, city, state)) over w as is_new_version
    from customer_orders
    window w as (partition by customer_unique_id order by purchased_at, order_id)
),

numbered as (
    select
        *,
        cast(sum(is_new_version::int) over (
            partition by customer_unique_id order by purchased_at, order_id
            rows between unbounded preceding and current row
        ) as integer) as version_number
    from flagged
)

select
    md5(customer_unique_id || '-' || version_number) as customer_key,
    customer_id,
    customer_unique_id,
    version_number,
    zip_code_prefix,
    city,
    state,
    order_id,
    purchased_at
from numbered
