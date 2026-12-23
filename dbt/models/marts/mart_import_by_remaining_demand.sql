-- Why does France import? Share of the hours with net imports, by band of remaining demand
-- (consumption minus nuclear, wind and solar).
select
    {{ period('local_date') }} as period,
    cast(floor(remaining_demand_mw / 1000 / {{ var('band_width_gw') }}) * {{ var('band_width_gw') }}
        as integer) as band_from_gw,
    count(*) / 2 as hours,
    count(*) filter (where is_importing) / 2 as hours_importing,
    100 * count(*) filter (where is_importing) / count(*) as pct_hours_importing,
    avg(net_import_mw) as avg_net_import_mw
from {{ ref('fct_half_hourly') }}
where status <> 'missing'
group by all
