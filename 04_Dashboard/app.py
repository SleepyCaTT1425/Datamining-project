"""Interactive Formula 1 business-performance dashboard."""

from __future__ import annotations

import os
from pathlib import Path

import altair as alt
import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st
from dashboard_queries import (
    apply_filters,
    build_insights,
    calculate_kpis,
    dnf_by_circuit,
    driver_positions_gained,
    filter_standing_progression,
    load_dashboard_data,
    pit_time_by_team_season,
    strategy_finish_by_circuit,
    team_points_by_season,
    tyre_weather_strategy,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = Path(
    os.environ.get(
        "F1_DW_PATH",
        PROJECT_ROOT / "03_Data_Warehouse" / "f1_dw.duckdb",
    )
)
PLOT_CONFIG = {"displaylogo": False, "responsive": True}
F1_RED = "#e10600"


st.set_page_config(
    page_title="F1 Performance Analytics",
    page_icon="🏎️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.6rem; padding-bottom: 3rem;}
    [data-testid="stMetric"] {
        border: 1px solid rgba(128,128,128,.25);
        border-radius: .8rem;
        padding: .75rem 1rem;
        background: rgba(225,6,0,.035);
    }
    .coverage-note {
        border-left: 4px solid #e10600;
        padding: .6rem .9rem;
        background: rgba(225,6,0,.05);
        border-radius: .25rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(show_spinner=False)
def cached_dashboard_data(
    database_path: str, database_modified_ns: int
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Cache deterministic warehouse reads and invalidate after ETL rewrites the DB."""
    del database_modified_ns
    return load_dashboard_data(Path(database_path))


def chart_title(question: str, title: str) -> None:
    st.subheader(title)
    st.caption(question)


def render_plot(figure, key: str) -> None:
    figure.update_layout(
        margin={"l": 10, "r": 10, "t": 45, "b": 10},
        legend_title_text="",
        hoverlabel={"namelength": -1},
    )
    st.plotly_chart(
        figure,
        width="stretch",
        config=PLOT_CONFIG,
        key=key,
    )


st.title("🏎️ Formula 1 Performance Analytics")
st.caption(
    "Mini Data Warehouse Dashboard · Race results and pit-stop strategy · 2000–2024"
)

if not DATABASE_PATH.is_file():
    st.error(
        "ไม่พบ Data Warehouse กรุณารัน `python 02_ETL/03_transform_load.py` ก่อนเปิด Dashboard"
    )
    st.stop()

try:
    with st.spinner("กำลังอ่านข้อมูลจาก Data Warehouse..."):
        race_data, pit_data, driver_standings, constructor_standings = cached_dashboard_data(
            str(DATABASE_PATH), DATABASE_PATH.stat().st_mtime_ns
        )
except (duckdb.Error, OSError, ValueError) as error:
    st.error(
        "เปิด `f1_dw.duckdb` ไม่ได้ หากเปิดฐานข้อมูลนี้อยู่ใน DBeaver "
        "ให้ Disconnect/ปิด connection แล้วลองใหม่"
    )
    st.code(str(error))
    st.stop()

if race_data.empty:
    st.warning("Data Warehouse ไม่มีข้อมูลผลการแข่งขันสำหรับแสดง Dashboard")
    st.stop()

min_season = int(race_data["season_year"].min())
max_season = int(race_data["season_year"].max())
default_start = max(min_season, max_season - 4)

st.sidebar.header("Global Filters")
season_range = st.sidebar.slider(
    "Season range",
    min_value=min_season,
    max_value=max_season,
    value=(default_start, max_season),
)
constructors = st.sidebar.multiselect(
    "Constructor",
    sorted(race_data["constructor_name"].dropna().unique()),
    placeholder="All constructors",
)
drivers = st.sidebar.multiselect(
    "Driver",
    sorted(race_data["driver_name"].dropna().unique()),
    placeholder="All drivers",
)
circuits = st.sidebar.multiselect(
    "Circuit",
    sorted(race_data["circuit_name"].dropna().unique()),
    placeholder="All circuits",
)
st.sidebar.caption("เว้นตัวเลือกว่างไว้เพื่อแสดงทั้งหมด")

race_filtered = apply_filters(race_data, season_range, constructors, drivers, circuits)
pit_filtered = apply_filters(pit_data, season_range, constructors, drivers, circuits)

if race_filtered.empty:
    st.warning("ไม่พบข้อมูลตาม Filter ที่เลือก กรุณาลดเงื่อนไขการกรอง")
    st.stop()

kpis = calculate_kpis(race_filtered, pit_filtered)

st.subheader("Business Performance Summary")
kpi_1, kpi_2, kpi_3 = st.columns(3)
kpi_1.metric(
    "Total Points",
    f"{kpis['total_points']:,.1f}",
    help="SUM(points) จากผลการแข่งขันตาม Filter",
)
kpi_2.metric(
    "DNF Rate",
    "—" if kpis["dnf_rate_pct"] is None else f"{kpis['dnf_rate_pct']:.1f}%",
    help="จำนวน entries ที่ DNF ÷ entries ทั้งหมด × 100",
)
kpi_3.metric(
    "Average Valid Pit Stop",
    "—"
    if kpis["avg_valid_pit_sec"] is None
    else f"{kpis['avg_valid_pit_sec']:.2f} sec",
    help="AVG(pit_duration_sec) เฉพาะ pit stop ที่ผ่านกฎ 15–60 วินาที",
)
st.caption(
    f"Coverage: {kpis['race_entries']:,} race entries · "
    f"{kpis['valid_pit_stops']:,} valid pit stops"
)

st.divider()

left, right = st.columns(2)
with left:
    chart_title(
        "BQ1 · ทีมไหนทำคะแนนได้ดีที่สุดในแต่ละฤดูกาล และแนวโน้มเป็นอย่างไร",
        "Constructor Points by Season",
    )
    points = team_points_by_season(race_filtered)
    if points.empty:
        st.info("ไม่มีข้อมูลคะแนนตาม Filter")
    else:
        top_teams = (
            points.groupby("constructor_name")["points"].sum().nlargest(10).index
        )
        points_chart = points[points["constructor_name"].isin(top_teams)]
        fig = px.line(
            points_chart,
            x="season_year",
            y="points",
            color="constructor_name",
            markers=True,
            labels={
                "season_year": "Season",
                "points": "Total points",
                "constructor_name": "Constructor",
            },
        )
        fig.update_xaxes(dtick=1)
        render_plot(fig, "constructor-points")

with right:
    chart_title(
        "BQ2 · ทีมช่างของทีมไหนเข้าพิทได้เร็วที่สุด และเปลี่ยนแปลงอย่างไร",
        "Average Valid Pit-stop Time",
    )
    pit_trend = pit_time_by_team_season(pit_filtered)
    if pit_trend.empty:
        st.info("ไม่มี valid pit stop ตาม Filter")
    else:
        eligible_teams = (
            pit_trend.groupby("constructor_name")["valid_stops"]
            .sum()
            .nlargest(10)
            .index
        )
        pit_chart = pit_trend[pit_trend["constructor_name"].isin(eligible_teams)]
        fig = px.line(
            pit_chart,
            x="season_year",
            y="avg_pit_sec",
            color="constructor_name",
            markers=True,
            hover_data={"valid_stops": True, "avg_pit_sec": ":.2f"},
            labels={
                "season_year": "Season",
                "avg_pit_sec": "Average pit time (sec)",
                "constructor_name": "Constructor",
                "valid_stops": "Valid stops",
            },
        )
        fig.update_xaxes(dtick=1)
        render_plot(fig, "pit-time-trend")

st.divider()
chart_title(
    "ข้อมูล snapshot จาก Ergast API แสดงอันดับ คะแนน และจำนวนชัยชนะสะสมหลังจบแต่ละรอบ ห้ามนำค่าจากหลายรอบมาบวกกัน",
    "Championship standings progression by round",
)

standing_kind = st.segmented_control(
    "Standing type",
    options=["Driver", "Constructor"],
    default="Driver",
    key="standing-kind",
)
standing_data = (
    driver_standings if standing_kind == "Driver" else constructor_standings
)
if standing_data.empty:
    st.info("No Ergast standings snapshots are available in the warehouse.")
else:
    standing_seasons = sorted(standing_data["season_year"].dropna().unique())
    standing_season = st.selectbox(
        "Season for championship snapshots",
        options=standing_seasons,
        index=len(standing_seasons) - 1,
        format_func=lambda value: str(int(value)),
        key="standing-season",
    )
    standing_entity_column = (
        "driver_name" if standing_kind == "Driver" else "constructor_name"
    )
    selected_season_data = standing_data[
        standing_data["season_year"].eq(standing_season)
    ]
    entity_options = sorted(
        selected_season_data[standing_entity_column].dropna().unique()
    )
    final_round = selected_season_data["round_no"].max()
    default_entities = (
        selected_season_data[selected_season_data["round_no"].eq(final_round)]
        .sort_values("championship_position")[standing_entity_column]
        .dropna()
        .head(5)
        .tolist()
    )
    selected_entities = st.multiselect(
        f"{standing_kind}s to show",
        options=entity_options,
        default=default_entities,
        placeholder=f"Select {standing_kind.lower()}s (default: top five)",
        key="standing-entities",
    )
    standing_metric = st.segmented_control(
        "Snapshot measure",
        options=["Championship position", "Championship points", "Championship wins"],
        default="Championship position",
        key="standing-metric",
    )
    progression = filter_standing_progression(
        standing_data, standing_kind, standing_season, selected_entities
    )
    metric_column = {
        "Championship position": "championship_position",
        "Championship points": "championship_points",
        "Championship wins": "championship_wins",
    }[standing_metric]
    if progression.empty:
        st.info("No standings snapshots match the selected season and entities.")
    else:
        y_scale = (
            alt.Scale(reverse=True)
            if metric_column == "championship_position"
            else alt.Scale()
        )
        standings_chart = (
            alt.Chart(progression)
            .mark_line(point=True)
            .encode(
                x=alt.X("round_no:Q", title="Round", axis=alt.Axis(tickMinStep=1)),
                y=alt.Y(
                    f"{metric_column}:Q",
                    title=standing_metric,
                    scale=y_scale,
                ),
                color=alt.Color(f"{standing_entity_column}:N", title=standing_kind),
                tooltip=[
                    alt.Tooltip(f"{standing_entity_column}:N", title=standing_kind),
                    alt.Tooltip("round_no:Q", title="Round"),
                    alt.Tooltip("race_name:N", title="Race"),
                    alt.Tooltip("championship_position:Q", title="Position"),
                    alt.Tooltip("championship_points:Q", title="Points", format=".2f"),
                    alt.Tooltip("championship_wins:Q", title="Wins"),
                    alt.Tooltip("source_name:N", title="Source"),
                ],
            )
            .properties(height=380)
            .interactive()
        )
        st.altair_chart(standings_chart, width="stretch")
        st.caption(
            "Each point is the Ergast cumulative championship snapshot after that round; "
            "points and wins are not summed across rounds."
        )

left, right = st.columns(2)
with left:
    chart_title(
        "BQ3 · สนามไหนมีอัตรา DNF สูงที่สุด และสาเหตุหลักคืออะไร",
        "Highest DNF-rate Circuits",
    )
    circuit_dnf = dnf_by_circuit(race_filtered)
    circuit_dnf = circuit_dnf[circuit_dnf["entries"] >= 10].head(12)
    if circuit_dnf.empty:
        st.info("ต้องมีอย่างน้อย 10 race entries ต่อสนามเพื่อแสดง DNF Rate")
    else:
        fig = px.bar(
            circuit_dnf.sort_values("dnf_rate_pct"),
            x="dnf_rate_pct",
            y="circuit_name",
            color="top_cause",
            orientation="h",
            hover_data={"entries": True, "dnfs": True, "dnf_rate_pct": ":.1f"},
            labels={
                "dnf_rate_pct": "DNF rate (%)",
                "circuit_name": "Circuit",
                "top_cause": "Main cause",
            },
        )
        render_plot(fig, "dnf-circuit")

with right:
    chart_title(
        "BQ4 · สภาพอากาศและอุณหภูมิแทร็กสัมพันธ์กับยางและจำนวนครั้งเข้าพิทอย่างไร",
        "Pit-stop Frequency by Track Temperature & Tyre",
    )
    tyre_strategy = tyre_weather_strategy(pit_filtered)
    tyre_strategy = tyre_strategy[tyre_strategy["pit_stops"] >= 5]
    if tyre_strategy.empty:
        st.info("ข้อมูลยางและอากาศมีเฉพาะ OpenF1 ช่วง 2023–2024 ลองขยาย Season filter")
    else:
        fig = px.scatter(
            tyre_strategy,
            x="track_temp_band",
            y="pit_stops_per_race",
            color="compound",
            symbol="track_condition",
            size="pit_stops",
            hover_data={
                "races": True,
                "pit_stops": True,
                "avg_stint_laps": ":.1f",
                "pit_stops_per_race": ":.2f",
            },
            labels={
                "track_temp_band": "Track-temperature band",
                "pit_stops_per_race": "Pit stops per race",
                "compound": "Tyre compound",
                "track_condition": "Track condition",
                "pit_stops": "Pit stops",
                "races": "Races",
                "avg_stint_laps": "Average stint (laps)",
            },
        )
        render_plot(fig, "tyre-weather")

left, right = st.columns(2)
with left:
    chart_title(
        "BQ5 · นักขับคนไหนไต่อันดับจากกริดได้ดีที่สุด",
        "Average Positions Gained",
    )
    driver_gains = driver_positions_gained(race_filtered)
    driver_gains = driver_gains[driver_gains["race_entries"] >= 5].head(15)
    if driver_gains.empty:
        st.info("ต้องมีอย่างน้อย 5 race entries ต่อนักขับเพื่อแสดงผล")
    else:
        fig = px.bar(
            driver_gains.sort_values("avg_positions_gained"),
            x="avg_positions_gained",
            y="driver_name",
            orientation="h",
            color="avg_positions_gained",
            color_continuous_scale=["#f7b7b4", F1_RED],
            hover_data={"race_entries": True, "avg_positions_gained": ":.2f"},
            labels={
                "avg_positions_gained": "Average positions gained",
                "driver_name": "Driver",
                "race_entries": "Race entries",
            },
        )
        fig.update_layout(coloraxis_showscale=False)
        render_plot(fig, "driver-gains")

with right:
    chart_title(
        "BQ6 · กลยุทธ์ 1-stop, 2-stop และ 3+-stop ให้อันดับปลายทางต่างกันอย่างไรในแต่ละสนาม",
        "Pit Strategy vs Finish Position by Circuit",
    )
    strategies = strategy_finish_by_circuit(race_filtered, pit_filtered)
    if strategies.empty:
        st.info("ไม่มีข้อมูลผลการแข่งขันและ pit stop ที่เชื่อมกันตาม Filter")
    else:
        top_circuits = (
            strategies.groupby("circuit_name")["entries"].sum().nlargest(8).index
        )
        strategies = strategies[strategies["circuit_name"].isin(top_circuits)]
        fig = px.bar(
            strategies,
            x="circuit_name",
            y="avg_finish_position",
            color="strategy",
            barmode="group",
            hover_data={"entries": True, "avg_finish_position": ":.2f"},
            category_orders={"strategy": ["1 stop", "2 stops", "3+ stops"]},
            labels={
                "circuit_name": "Circuit",
                "strategy": "Pit strategy",
                "avg_finish_position": "Average finish position (lower is better)",
                "entries": "Race entries",
            },
        )
        render_plot(fig, "strategy-finish")

st.divider()
st.subheader("Insights & Recommendations")
st.caption("สร้างจากข้อมูลหลังใช้ Filter · เป็นความสัมพันธ์เชิงพรรณนา ไม่ใช่ข้อสรุปเชิงเหตุและผล")
insights = build_insights(race_filtered, pit_filtered)
for number, insight in enumerate(insights, start=1):
    st.markdown(f"**{number}.** {insight}")

st.markdown(
    """
    <div class="coverage-note">
      <b>Data coverage:</b> Race results cover 2000–2024. Pit-stop records begin in 2011.
      Tyre and detailed weather enrichment come from OpenF1 for 2023–2024.
    </div>
    """,
    unsafe_allow_html=True,
)

with st.expander("ดูข้อมูลสรุปและดาวน์โหลด"):
    summary_table = team_points_by_season(race_filtered).rename(
        columns={
            "season_year": "Season",
            "constructor_name": "Constructor",
            "points": "Total Points",
        }
    )
    st.dataframe(summary_table, width="stretch", hide_index=True)
    st.download_button(
        "Download filtered team points (CSV)",
        data=summary_table.to_csv(index=False).encode("utf-8-sig"),
        file_name="f1_filtered_team_points.csv",
        mime="text/csv",
    )

st.caption(
    "Dashboard facts: Formula 1 CSV + OpenF1 API · DuckDB also stores Ergast standings snapshots · "
    "Valid pit stop = 15–60 seconds"
)
