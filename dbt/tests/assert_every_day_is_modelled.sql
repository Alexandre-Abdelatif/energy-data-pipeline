-- Every loaded day is in the fact table, with its best version.
select v.*
from {{ ref('int_current_versions') }} as v
left join {{ ref('fct_daily') }} as d using (local_date)
where d.local_date is null
union all
select v.*
from {{ ref('int_current_versions') }} as v
where v.batch_id not in (select batch_id from {{ ref('fct_half_hourly') }})
