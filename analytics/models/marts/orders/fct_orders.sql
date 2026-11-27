-- Bir satır = bir sipariş. Ürün satırı olmayan siparişler de dahil (775, çoğu
-- 'unavailable' ya da 'canceled'): iptal oranı gibi metriklerin paydası bunlar olmadan eksik kalır.
with items as (
    select
        order_id,
        count(*)                  as item_count,
        count(distinct seller_id) as seller_count,
        sum(price)                as items_amount,
        sum(freight_value)        as freight_amount
    from {{ ref('stg_olist__order_items') }}
    group by 1
),

payments as (
    select
        order_id,
        sum(payment_value)  as payment_amount,
        max(installments)   as max_installments,
        -- Birden fazla ödeme yöntemi olabiliyor (ör. kart + kupon). En büyük tutarlıyı al.
        first(payment_type order by payment_value desc, payment_sequential) as primary_payment_type
    from {{ ref('stg_olist__order_payments') }}
    group by 1
),

reviews as (
    -- 547 siparişin birden fazla yorumu var. En son cevaplananı siparişin puanı sayıyoruz.
    select order_id, review_score
    from {{ ref('stg_olist__order_reviews') }}
    qualify row_number() over (
        partition by order_id order by answered_at desc, created_at desc, review_id
    ) = 1
),

orders as (
    select
        o.*,
        -- 6 iptal siparişte teslim tarihi dolu, 8 'delivered' siparişte boş.
        -- Teslim tarihini sadece durumu 'delivered' olan siparişlerde tutuyoruz.
        case when o.order_status = 'delivered' then o.delivered_at end as valid_delivered_at
    from {{ ref('stg_olist__orders') }} o
)

select
    o.order_id,
    cv.customer_key,
    cv.customer_unique_id,
    o.order_status,
    o.order_status = 'canceled'          as is_canceled,
    o.purchased_at,
    cast(o.purchased_at as date)         as order_date,
    o.approved_at,
    o.shipped_at,
    o.valid_delivered_at                 as delivered_at,
    cast(o.valid_delivered_at as date)   as delivered_date,
    o.estimated_delivery_date,
    o.valid_delivered_at is not null     as is_delivered,

    -- Teslim metrikleri sadece teslim edilmiş siparişlerde dolu, diğerlerinde NULL.
    date_diff('day', cast(o.purchased_at as date), cast(o.valid_delivered_at as date)) as delivery_days,
    date_diff('day', o.estimated_delivery_date, cast(o.valid_delivered_at as date))    as days_vs_estimate,
    cast(o.valid_delivered_at as date) > o.estimated_delivery_date                      as is_late,
    case
        when o.valid_delivered_at is null                                   then 'not_delivered'
        when cast(o.valid_delivered_at as date) > o.estimated_delivery_date then 'late'
        else 'on_time'
    end                                                                                 as delivery_status,

    coalesce(i.item_count, 0)            as item_count,
    coalesce(i.seller_count, 0)          as seller_count,
    coalesce(i.items_amount, 0)          as items_amount,
    coalesce(i.freight_amount, 0)        as freight_amount,
    p.payment_amount,                    -- 1 siparişte ödeme kaydı yok -> NULL
    p.max_installments,
    p.primary_payment_type,
    r.review_score,                      -- 768 siparişte yorum yok -> NULL
    r.review_score is not null           as has_review
from orders o
join {{ ref('int_olist__customer_versions') }} cv on cv.customer_id = o.customer_id
left join items    i on i.order_id = o.order_id
left join payments p on p.order_id = o.order_id
left join reviews  r on r.order_id = o.order_id
