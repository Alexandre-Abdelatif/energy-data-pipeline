"""Write the tables of reports/ and the charts of docs/ from the marts."""

import csv
import logging
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap

from energy_pipeline.config import PROJECT_DIR
from energy_pipeline.warehouse import connect

log = logging.getLogger(__name__)

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
BLUES = LinearSegmentedColormap.from_list("blues", ["#ffffff", "#84b9f3", "#257de0", "#0e3d7e"])
SOURCE_NOTE = "Source: RTE, eco2mix, mainland France without Corsica. Own calculations."
MIN_HOURS = 50  # a band with fewer hours than this is not drawn
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

TABLES = {
    "yearly_summary": """
        select year, days, hours_importing, round(pct_hours_importing, 2) as pct_hours_importing,
               round(net_import_twh, 2) as net_import_twh, round(consumption_twh, 1)
               as consumption_twh, round(avg_nuclear_mw) as avg_nuclear_mw,
               round(avg_wind_solar_mw) as avg_wind_solar_mw, peak_consumption_mw
        from marts.mart_yearly_summary order by year""",
    "imports_by_remaining_demand": """
        select period, band_from_gw, hours, hours_importing,
               round(pct_hours_importing, 1) as pct_hours_importing,
               round(avg_net_import_mw) as avg_net_import_mw
        from marts.mart_import_by_remaining_demand order by period, band_from_gw""",
    "monthly_reconciliation": """
        select strftime(month_start, '%Y-%m') as month, round(consumption_gwh, 1)
               as consumption_gwh, rte_consumption_gwh,
               round(consumption_gap_pct, 2) as consumption_gap_pct,
               round(net_import_gwh, 1) as net_import_gwh, rte_net_import_gwh,
               round(net_import_gap_gwh, 1) as net_import_gap_gwh
        from marts.mart_monthly_reconciliation order by month_start""",
    "yearly_peak_check": "select * from marts.mart_yearly_peak_check order by year",
    # Each line of this table is a figure quoted in the README.
    "key_figures": """
        with recent as (
            select *, remaining_demand_mw >= 15000 as is_tight,
                   month(local_date) in (11, 12, 1, 2, 3) as is_winter,
                   hour(start_local) between 10 and 17 as is_midday,
                   isodow(local_date) >= 6 as is_weekend
            from marts.fct_half_hourly where local_date >= '2024-01-01' and is_importing
        ),
        days as (
            select local_date, count(*) / 2 as tight_hours from recent
            where is_tight group by local_date
        ),
        usual_rates as (
            select band_from_gw, hours_importing / hours as rate
            from marts.mart_import_by_remaining_demand where period = '2012-2021'
        ),
        expected_2022 as (
            select 100 * avg(rate) as pct
            from marts.fct_half_hourly
            inner join usual_rates
                on band_from_gw = floor(remaining_demand_mw / 5000) * 5
            where year(local_date) = 2022
        )
        select 'last day loaded' as figure, max(local_date)::varchar as value
        from marts.fct_daily
        union all select 'days since 2024', count(*)::varchar
        from marts.fct_daily where local_date >= '2024-01-01'
        union all select 'import hours since 2024', (count(*) / 2)::varchar from recent
        union all select '... percent of all hours', round(100 * count(*) / (
            select count(*) from marts.fct_half_hourly where local_date >= '2024-01-01'
            and status <> 'missing'), 2)::varchar from recent
        union all select '... November to March',
            (count(*) filter (where is_winter) / 2)::varchar from recent
        union all select '... November to March, remaining demand above 15 GW',
            (count(*) filter (where is_winter and is_tight) / 2)::varchar from recent
        union all select '... April to October',
            (count(*) filter (where not is_winter) / 2)::varchar from recent
        union all select '... April to October, from 10:00 to 18:00',
            (count(*) filter (where not is_winter and is_midday) / 2)::varchar from recent
        union all select '... April to October, on a weekend',
            (count(*) filter (where not is_winter and is_weekend) / 2)::varchar from recent
        union all select '... April to October, average remaining demand (MW)',
            round(avg(remaining_demand_mw) filter (where not is_winter))::varchar from recent
        union all select 'days since 2024 with 6 hours or more of tight imports',
            count(*)::varchar from days where tight_hours >= 6
        union all select '... their dates', string_agg(local_date::varchar, ' ' order by local_date)
        from days where tight_hours >= 6
        union all select 'import hours in 2022, percent', round(pct_hours_importing, 1)::varchar
        from marts.mart_yearly_summary where year = 2022
        union all select '... expected with the 2012-2021 rates at the same remaining demand',
            round(pct, 1)::varchar from expected_2022""",
}


def _write_tables(con: duckdb.DuckDBPyConnection) -> None:
    folder = PROJECT_DIR / "reports"
    folder.mkdir(exist_ok=True)
    for name, sql in TABLES.items():
        cursor = con.execute(sql)
        with (folder / f"{name}.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(column[0] for column in cursor.description)
            writer.writerows(cursor.fetchall())


def _style(ax: Axes, grid_axis: str = "y") -> None:
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#c2c2c2")
    ax.tick_params(colors=MUTED, length=0)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _save(figure: plt.Figure, name: str, title: str) -> None:
    figure.suptitle(title, x=0.01, ha="left", fontsize=13, fontweight="bold", color=INK)
    figure.text(0.01, 0.005, SOURCE_NOTE, fontsize=8, color=MUTED)
    figure.tight_layout(rect=(0, 0.03, 1, 0.98))
    path = PROJECT_DIR / "docs" / name
    figure.savefig(path, dpi=130, metadata={"Software": None})
    plt.close(figure)
    log.info("wrote %s", path)


def _chart_years(con: duckdb.DuckDBPyConnection) -> None:
    rows = con.execute(
        "select year, pct_hours_importing, avg_nuclear_mw / 1000 "
        "from marts.mart_yearly_summary order by year"
    ).fetchall()
    years, shares, nuclear = zip(*rows, strict=True)
    figure, (top, bottom) = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
    for ax, values, label, color, text in (
        (top, shares, "Hours with net imports (% of the year)", BLUE, "{:.1f}%"),
        (bottom, nuclear, "Average nuclear output (GW)", MUTED, "{:.0f}"),
    ):
        bars = ax.bar(years, values, width=0.7, color=color)
        ax.bar_label(bars, [text.format(v) for v in values], fontsize=9, color=INK, padding=2)
        ax.set_title(label, loc="left", fontsize=10, color=INK)
        ax.margins(y=0.15)
        _style(ax)
    bottom.set_xticks(years, [*map(str, years[:-1]), f"{years[-1]}*"])
    bottom.set_xlabel("* year in progress", fontsize=8, color=MUTED, loc="right")
    _save(figure, "imports_by_year.png", "2022 was the exception: little nuclear, many imports")


def _chart_remaining_demand(con: duckdb.DuckDBPyConnection) -> None:
    figure, ax = plt.subplots(figsize=(9, 5))
    periods = (("2012-2021", BLUE), ("2022-2023", ORANGE), ("since 2024", AQUA))
    for period, color in periods:
        rows = con.execute(
            "select band_from_gw, pct_hours_importing from marts.mart_import_by_remaining_demand "
            "where period = ? and hours >= ? and band_from_gw >= -10 order by 1",
            [period, MIN_HOURS],
        ).fetchall()
        if rows:
            bands, shares = zip(*rows, strict=True)
            ax.plot(bands, shares, marker="o", linewidth=2, markersize=7, color=color, label=period)
    ticks = range(-10, 35, 5)
    ax.set_xticks(ticks, [f"{t} to {t + 5}" for t in ticks])
    ax.set_xlabel("Remaining demand: consumption minus nuclear, wind and solar (GW)", color=MUTED)
    ax.set_title("Hours with net imports (% of the hours in the band)", loc="left", fontsize=10)
    ax.set_ylim(-3, 105)
    ax.legend(frameon=False, loc="upper left")
    _style(ax)
    _save(
        figure,
        "imports_by_remaining_demand.png",
        "The more demand is left after nuclear, wind and solar, the more France imports",
    )


def _chart_calendar(con: duckdb.DuckDBPyConnection) -> None:
    rows = con.execute(
        "select month, local_hour, 100 * sum(hours_importing) / sum(hours) "
        "from marts.mart_import_calendar where year >= 2024 group by all"
    ).fetchall()
    grid = [[0.0] * 24 for _ in MONTHS]
    for month, hour, share in rows:
        grid[month - 1][hour] = share
    figure, ax = plt.subplots(figsize=(9, 5))
    image = ax.imshow(grid, cmap=BLUES, vmin=0, aspect="auto")
    ax.set_xticks(range(0, 24, 2), [f"{hour:02}:00" for hour in range(0, 24, 2)])
    ax.set_yticks(range(12), MONTHS)
    ax.set_xticks([x - 0.5 for x in range(25)], minor=True)
    ax.set_yticks([y - 0.5 for y in range(13)], minor=True)
    ax.grid(which="minor", color="white", linewidth=1.5)
    ax.tick_params(which="both", length=0, colors=MUTED)
    ax.spines[:].set_visible(False)
    ax.set_xlabel("Hour of the day, French time", color=MUTED)
    bar = figure.colorbar(image, ax=ax, pad=0.02)
    bar.set_label("Hours with net imports (%)", color=MUTED)
    bar.outline.set_visible(False)
    bar.ax.tick_params(length=0, colors=MUTED)
    _save(
        figure,
        "import_calendar.png",
        "Since 2024: imports on winter days, and around midday in spring",
    )


def write_report(warehouse: Path) -> None:
    """Write every table and chart."""
    with connect(warehouse) as con:
        _write_tables(con)
        _chart_years(con)
        _chart_remaining_demand(con)
        _chart_calendar(con)
