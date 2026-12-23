-- Our monthly totals next to those RTE publishes in another dataset. Full months only.
with ours as (
    select
        cast(date_trunc('month', local_date) as date) as month_start,
        sum(consumption_gwh) as consumption_gwh,
        sum(production_gwh) as production_gwh,
        sum(pumping_gwh) as pumping_gwh,
        sum(net_import_gwh) as net_import_gwh,
        sum(missing_half_hours) as missing_half_hours
    from {{ ref('fct_daily') }}
    where nature <> 'realtime'
    group by all
    having count(*) = day(last_day(month_start))
)

select
    ours.month_start,
    ours.missing_half_hours,
    ours.consumption_gwh,
    rte.consumption_gwh as rte_consumption_gwh,
    100 * (rte.consumption_gwh - ours.consumption_gwh) / rte.consumption_gwh as consumption_gap_pct,
    ours.net_import_gwh,
    rte.net_import_gwh as rte_net_import_gwh,
    ours.net_import_gwh - rte.net_import_gwh as net_import_gap_gwh
from ours
inner join {{ ref('stg_rte_monthly_balance') }} as rte using (month_start)
