{#
  SCD Type 2: müşteri + güncel adresi.

  Strateji "timestamp": stg_customer.updated_at ileri gittiğinde (simulate_changes.py
  bir müşteriyi taşıdığında) eski satır kapanır (dbt_valid_to dolar) ve yeni satır
  açılır. dbt_valid_from/dbt_valid_to, dbt'nin çalıştığı an DEĞİL updated_at
  değeridir; bu sayede taşınmayı geçmiş bir tarihe (ör. 2001-07-01) koyabiliyoruz
  ve 1998-2003 arasındaki satışlar doğru versiyona bağlanabiliyor.

  Adres kolonları snapshot'a dahil: amaç, "sipariş anında müşteri hangi eyaletteydi"
  sorusunu cevaplamak.
#}
{% snapshot customer_snapshot %}

{{
    config(
        target_schema='snapshots',
        unique_key='customer_sk',
        strategy='timestamp',
        updated_at='updated_at',
    )
}}

select
    c.customer_sk,
    c.customer_id,
    c.salutation,
    c.first_name,
    c.last_name,
    c.email,
    c.is_preferred,
    c.birth_year,
    c.birth_country,
    c.current_addr_sk as address_sk,
    a.street,
    a.city,
    a.county,
    a.state,
    a.zip,
    a.country,
    c.updated_at
from {{ ref('stg_customer') }} c
left join {{ ref('stg_customer_address') }} a
    on a.address_sk = c.current_addr_sk

{% endsnapshot %}
