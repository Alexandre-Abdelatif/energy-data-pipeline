-- The highest half-hour of each full year next to the peak RTE publishes in another dataset.
with ours as (
    select
        year(local_date) as year,
        max(consumption_mw) as peak_mw,
        arg_max(start_local, consumption_mw) as peak_start_local
    from {{ ref('fct_half_hourly') }}
    group by all
    having count(distinct local_date) >= 365
)

select
    ours.*,
    rte.peak_mw as rte_peak_mw,
    rte.peak_date as rte_peak_date
from ours
inner join {{ ref('stg_rte_yearly_peak') }} as rte using (year)
