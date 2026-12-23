-- When in the year and in the day? One row per year, month and hour of the day (French time).
-- An import is called tight when the remaining demand is high, see var tight_from_gw.
select
    year(local_date) as year,
    month(local_date) as month,
    hour(start_local) as local_hour,
    count(*) / 2 as hours,
    count(*) filter (where is_importing) / 2 as hours_importing,
    count(*) filter (
        where is_importing and remaining_demand_mw >= 1000 * {{ var('tight_from_gw') }}
    ) / 2 as hours_importing_tight,
    coalesce({{ gwh('greatest(net_import_mw, 0)') }}, 0) as import_gwh
from {{ ref('fct_half_hourly') }}
where status <> 'missing'
group by all
