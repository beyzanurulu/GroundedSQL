-- int_web_returns_with_sales iadeyi satışa INNER JOIN ile bağlıyor. Eşleşmeyen bir iade
-- olursa sessizce kaybolur; bu test ham tablo ile fact'in satır sayısını karşılaştırır.
with counts as (
    select
        (select count(*) from {{ source('raw', 'web_returns') }}) as raw_rows,
        (select count(*) from {{ ref('fct_web_returns') }})       as fact_rows
)
select * from counts where raw_rows <> fact_rows
