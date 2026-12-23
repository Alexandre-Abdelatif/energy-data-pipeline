-- A few half-hours are missing at the source. They stay empty, and are listed here.
{{ config(severity='warn') }}
select local_date, start_local
from {{ ref('fct_half_hourly') }}
where status = 'missing'
