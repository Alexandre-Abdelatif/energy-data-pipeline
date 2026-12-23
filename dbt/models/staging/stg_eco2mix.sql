-- Typed rows with a correct UTC time. The source publishes 96 rows every day, which is wrong twice
-- a year:
--   * in March it publishes the hour from 02:00 to 03:00, which does not exist. These rows repeat
--     neighbouring values, and their label does not agree with their own timestamp: removed here;
--   * in October the hour from 02:00 to 03:00 happens twice but is published once. The values are
--     those of the first one (see docs/methodology.md), the timestamp is that of the second one:
--     moved back by one hour here.
with labelled as (
    select
        *,
        strptime("date" || ' ' || heure, '%Y-%m-%d %H:%M') as published_local,
        timezone('UTC', cast(date_heure as timestamptz)) as published_utc
    from {{ source('raw', 'eco2mix') }}
),

compared as (
    select
        *,
        -- French local time one hour before, and at, the published timestamp
        timezone('Europe/Paris', timezone('UTC', published_utc)) as local_at_utc,
        timezone('Europe/Paris', timezone('UTC', published_utc - interval 1 hour))
            as local_one_hour_before,
        count(*) over (partition by batch_id, published_local) as times_published
    from labelled
)

select
    batch_id,
    case
        when local_one_hour_before = published_local and times_published = 1
            then published_utc - interval 1 hour
        else published_utc
    end as quarter_start_utc,
    published_local,
    day as local_date,
    {% for source_name, name in measures().items() %}
    {{ to_number(source_name) }} as {{ name }}{{ "," if not loop.last }}
    {% endfor %}
from compared
where published_local = local_at_utc
