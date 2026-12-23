-- The other tests pass on an empty table. This one does not.
select 'fct_half_hourly is empty' as problem
where not exists (select 1 from {{ ref('fct_half_hourly') }} where status = 'published')
