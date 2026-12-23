-- Highest gross consumption of each year, published by RTE.
select
    year(cast(date_du_max_conso as date)) as year,
    cast(date_du_max_conso as date) as peak_date,
    1000 * cast(pic_annuel_consommation as double) as peak_mw
from {{ source('raw', 'rte_yearly_peak') }}
