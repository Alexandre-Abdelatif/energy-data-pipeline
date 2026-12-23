-- Every day has the number of half-hours of its real length: 46, 48 or 50.
select
    local_date,
    count(*) as half_hours,
    count(distinct start_utc) as distinct_half_hours
from {{ ref('fct_half_hourly') }}
group by local_date
having
    count(*) <> count(distinct start_utc)
    or count(*) <> 2 * date_diff(
        'hour',
        timezone('Europe/Paris', cast(local_date as timestamp)),
        timezone('Europe/Paris', cast(local_date + 1 as timestamp))
    )
