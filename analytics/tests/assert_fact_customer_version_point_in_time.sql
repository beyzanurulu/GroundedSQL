-- Fact'lerdeki customer_key, satış tarihinde geçerli olan müşteri versiyonu olmalı.
--
-- relationships testi sadece anahtarın dim_customer'da VAR olduğunu kontrol eder; kapanmış
-- versiyonlar da dim'de durduğu için eskimiş bir anahtar o testi geçer. Bu durum, geçmiş
-- tarihli bir müşteri değişikliğinden sonra incremental fct_web_sales tam yenilenmezse
-- oluşur (bkz. fct_web_sales.sql başlığı).
with sales_check as (
    select 'fct_web_sales' as fact, f.order_number, f.item_sk, f.customer_key, f.sold_date
    from {{ ref('fct_web_sales') }} f
    join {{ ref('dim_customer') }} c on c.customer_key = f.customer_key
    where f.customer_key <> '-1'
      and (
            f.customer_sk <> c.customer_sk
         or (f.sold_date is null and not c.is_current)
         or (f.sold_date is not null and not (
                cast(f.sold_date as timestamp) >= c.valid_from
            and cast(f.sold_date as timestamp) <  c.valid_to))
      )
),

returns_check as (
    -- iade, bağlı olduğu satışla aynı müşteri versiyonunu taşımalı
    select 'fct_web_returns' as fact, r.order_number, r.item_sk, r.customer_key, r.sold_date
    from {{ ref('fct_web_returns') }} r
    join {{ ref('fct_web_sales') }} s
        on s.order_number = r.order_number and s.item_sk = r.item_sk
    where r.customer_key <> s.customer_key
)

select * from sales_check
union all
select * from returns_check
