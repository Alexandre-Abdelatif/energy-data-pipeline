-- History of the corrections: each version of a day next to the version it replaced.
with versions as (
    select
        b.batch_id,
        b.local_date,
        b.nature,
        b.loaded_at,
        avg(s.consumption_mw) as avg_consumption_mw,
        avg(s.nuclear_mw) as avg_nuclear_mw,
        avg(s.net_import_mw) as avg_net_import_mw
    from {{ ref('stg_batches') }} as b
    inner join {{ ref('stg_eco2mix') }} as s using (batch_id)
    group by all
)

select
    *,
    lag(nature) over day_order as previous_nature,
    avg_consumption_mw - lag(avg_consumption_mw) over day_order as consumption_change_mw,
    avg_nuclear_mw - lag(avg_nuclear_mw) over day_order as nuclear_change_mw,
    avg_net_import_mw - lag(avg_net_import_mw) over day_order as net_import_change_mw
from versions
window day_order as (partition by local_date order by batch_id)
