"""Generates the Grafana dashboard for the Splash LLM inference server.

Writes the dashboard JSON to `target/`. `mise run build-splash` generates it,
`mise run deploy` also copies every generated JSON into Grafana's `dashboard-storage`
directory for import.
"""

from pathlib import Path

from grafana_foundation_sdk.builders import dashboard, heatmap
from grafana_foundation_sdk.builders import prometheus
from grafana_foundation_sdk.builders import stat
from grafana_foundation_sdk.builders import timeseries
from grafana_foundation_sdk.builders import common as panel_options
from grafana_foundation_sdk.cog.encoder import JSONEncoder
from grafana_foundation_sdk.models import common
from grafana_foundation_sdk.models import dashboard as dashboard_model
from grafana_foundation_sdk.models import heatmap as heatmap_model
from grafana_foundation_sdk.models import prometheus as prometheus_model
from grafana_foundation_sdk.models import units

import splash_promql as splash


OUTPUT_DIR = Path(__file__).with_name("target")
OUTPUT_PATH = OUTPUT_DIR / "splash-llm-inference-dashboard.json"

# Grafana talks to the VictoriaMetrics backend through its Prometheus datasource.
PROMETHEUS_DATASOURCE = common.DataSourceRef(type_val="prometheus", uid="Prometheus")
QUERY_REFERENCE_IDS = "ABCDEFGH"

# Grafana's unit registry has no token/sec entry; an unrecognised unit id is
# used verbatim as the value's suffix, so token rates can name their own unit.
TOKENS_PER_SECOND_UNIT = "tok/s"

# A per-minute token total, on the right axis of the prefill chart: same custom
# suffix mechanism, since the registry's token units are all rates.
TOKEN_COUNT_UNIT = "tok"

# A heatmap cell counts whole samples for one step. Grafana's unit registry has
# no entry for that, and the panel's unit used to be the histogram's own -- which
# is how a value of 0.0167 came out labelled "16.7 ms". An unrecognised id is
# used verbatim as the value's suffix, the way `tok/s` is, so cells and the colour
# legend read as requests.
REQUEST_COUNT_UNIT = "requests"

# The one distribution that does not sample requests: `splash_output_interval_seconds`
# takes a sample per emitted token, so its cells would be mislabelled as requests.
INTERVAL_COUNT_UNIT = "intervals"

# The step a heatmap draws has to equal the `increase()` window its query sums:
# a finer step would count one request in several overlapping windows. 100 points
# is more resolution than an hour of per-request traffic has to offer.
BUCKET_STEP = "1m"
HEATMAP_MAX_DATA_POINTS = 100

# Stat columns of the legend table, named after Grafana's reduce operations: the
# range states what a series did at its best and worst, and `lastNotNull` -- which
# Grafana heads as "Last *" -- is where it stands now, the number a big-value
# panel would otherwise have to carry.
OVERVIEW_STATS = ("min", "max", "lastNotNull")

FULL_WIDTH = 12
CARD_WIDTH = 4
# Three columns instead of four: the cards whose reading is one number each narrow
# to free the row for the live scheduler panel, so the cards row is 4+4+4+3+3+3+3
# = 24 with nothing wrapping onto a second line.
CARD_WIDTH_COMPACT = 3
GRID_WIDTH = 24
STRIP_HEIGHT = 2
CARD_HEIGHT = 3
# Two rows taller than six: the shape of an hour of traffic is what these charts
# are read for, and the bucket heatmaps stack about forty `le` bounds down the
# y axis, which six rows renders as slivers.
CHART_HEIGHT = 8
# Narrower questions than the cockpit charts, but the shape still has to be
# readable rather than a fringe under a legend.
MINOR_CHART_HEIGHT = 6
FIRST_PANEL_ID = 1

# A light bar has no number to dominate, so the words are sized explicitly
# rather than left to the panel's fit-to-box heuristic, which picks sizes that
# vanish at five fields wide.
STATE_LABEL_SIZE = 13
STATE_VALUE_SIZE = 22

# The heatmap's own d3 scheme. `Cool` -- the cyan-to-magenta ramp -- keeps the
# hot band distinguishable from the sparse ticks in a way Viridis's green-on-dark
# gradient does not when most of the plot is empty.
HEATMAP_SCHEME = "Cool"

GREEN, YELLOW, RED = "green", "yellow", "red"

TTFT_STEPS = [(None, GREEN), (2_000, YELLOW), (8_000, RED)]
ITL_STEPS = [(None, GREEN), (25, YELLOW), (50, RED)]
ACCEPTANCE_STEPS = [(None, RED), (0.25, YELLOW), (0.5, GREEN)]

# State gauges that arrive as a number standing in for a label: each level names
# itself and keeps the colour its threshold would have implied.
READINESS_LEVELS = {0: ("not ready", RED), 1: ("ready", GREEN)}
METAL_HEALTH_LEVELS = {0: ("unhealthy", RED), 1: ("healthy", GREEN)}
THERMAL_STATE_LEVELS = {0: ("nominal", GREEN), 1: ("fair", YELLOW), 2: ("serious", RED), 3: ("critical", RED)}
MEMORY_PRESSURE_LEVELS = {0: ("normal", GREEN), 1: ("warning", YELLOW), 2: ("critical", RED)}
DISK_WRITES_LEVELS = {0: ("open", GREEN), 1: ("budget", YELLOW), 2: ("closed", RED)}

# The cockpit's state light bar: one panel, one field per ordinal state. Field
# names are the category, the mapped value is the state, so the two never print
# the same word twice.
STRIP_FIELDS = (
    ("readiness", splash.gauge(splash.READY), READINESS_LEVELS),
    ("metal health", splash.gauge(splash.METAL_HEALTHY), METAL_HEALTH_LEVELS),
    ("thermal", splash.thermal_state_level(), THERMAL_STATE_LEVELS),
    ("memory pressure", splash.memory_pressure_level(), MEMORY_PRESSURE_LEVELS),
    ("disk writes", splash.disk_writes_gated_level(), DISK_WRITES_LEVELS),
)

# Evaluation steps that match the windows being queried, so a rate is always
# evaluated against the same span it describes.
BURST_INTERVAL = f"{splash.BURST_INTERVAL_SECONDS}s"
ACCEPTANCE_INTERVAL = f"{splash.ACCEPTANCE_WINDOW_SECONDS}s"
# Grafana's finest step, and what both scheduler panels read at: for the
# live panel it matches the occupancy window the query maxes over.
SCHEDULER_INTERVAL = f"{splash.OCCUPANCY_WINDOW_SECONDS}s"
# An amortized ratio's windows overlap on purpose: each step moves the same
# wide window forward, which is what makes its trend readable.
AMORTIZED_INTERVAL = "5m"
# The reuse share's ema is stepped at its own 20s window, not at a minute.
REUSE_EMA_INTERVAL = f"{splash.REUSE_EMA_WINDOW_SECONDS}s"

# Smoothed series are drawn dashed, and their legend names are shared with the
# field overrides that style them so label and style cannot drift apart.
PREFILL_EMA_LEGEND = f"prefill (EMA {splash.SMOOTHING_ALPHA})"
DECODE_EMA_LEGEND = f"decode (EMA {splash.SMOOTHING_ALPHA})"
ACCEPTANCE_EMA_LEGEND = f"acceptance rate (EMA {splash.SMOOTHING_ALPHA})"
REUSE_SHARE_EMA_LEGEND = f"reuse share (EMA {splash.REUSE_SMOOTHING_ALPHA})"
DASHED_LINE = common.LineStyle(fill="dash", dash=[10, 10])
DOTTED_LINE = common.LineStyle(fill="dot", dash=[0, 10])
# A tighter dot for the denial bars: at a 1m step each bar is narrow, and a
# 0,10 pattern leaves most of its edge undrawn at the panel's width.
DOTTED_EDGE = common.LineStyle(fill="dot", dash=[0, 3, 3])

# The memory panel's five readings are named here because the field overrides
# address them by name: the stack's members are selected with a regexp built from
# these same legends, so a renamed series cannot silently leave the stack.
MEMORY_LIMIT_LEGEND = "limit"
MEMORY_CURRENT_LEGEND = "current"
MEMORY_HEADROOM_LEGEND = "headroom"
MEMORY_PEAK_LEGEND = "peak"
DENIED_RESERVATIONS_LEGEND = "denied reservations"
MEMORY_STACK_GROUP = "A"
MEMORY_STACK_PATTERN = f"({MEMORY_CURRENT_LEGEND}|{MEMORY_HEADROOM_LEGEND})"

# A stacked band that is meant to be read, not compared point-for-point: light
# enough that the lines crossing it stay visible.
STACK_FILL_OPACITY = 20

# A series whose window is a minute -- a `rate(...[1m])` scaled to per-minute, or
# an `increase(...[1m])` total -- wants a step equal to that window: a finer
# step repeats one window's total across several points, a coarser one hides
# the window entirely. Derived from the window so the two cannot drift.
PER_MINUTE_INTERVAL = splash.ONE_MINUTE.strip("[]")

# A background band: fuller than the stack's fill, because nothing has to be read
# through it -- it sits behind the lines rather than between them.
BACKGROUND_FILL_OPACITY = 25

# The legend names the window, because the series is a per-minute total rather
# than a rate: the panel's other two series are tok/s on the left axis.
PREFILL_VOLUME_LEGEND = f"volume ({PER_MINUTE_INTERVAL})"
# Reuse is counted when a request arrives, so it is named by the window it is
# counted over -- the same quantity appears in the internals row.
REUSED_TOKENS_LEGEND = f"reused ({PER_MINUTE_INTERVAL})"
DEDUPLICATED_TOKENS_LEGEND = f"deduplicated kv tokens ({PER_MINUTE_INTERVAL})"
# The mean rather than the running total: this legend names what the division
# is over, since a bare `reused` would be read as a volume.
REUSED_PER_REQUEST_LEGEND = f"reused per request ({PER_MINUTE_INTERVAL})"
REUSE_SHARE_LEGEND = f"reuse share ({PER_MINUTE_INTERVAL})"


def query(
    expression: str, legend: str, ref_id: str = "A", *, interval: str | None = None
) -> prometheus.Dataquery:
    target = prometheus.Dataquery().expr(expression).legend_format(legend).ref_id(ref_id)
    if interval is not None:
        target.interval(interval)
    return target


def with_series(panel, *series_specs: tuple[str, str], interval: str | None = None):
    """Attach each (expression, legend) pair with the next free refId. A fixed
    `interval` keeps rate windows aligned with the evaluation buckets."""
    for ref_id, (expression, legend) in zip(QUERY_REFERENCE_IDS, series_specs):
        panel.with_target(query(expression, legend, ref_id, interval=interval))
    return panel


def with_distributions(panel, *expressions: str, interval: str = BUCKET_STEP):
    """Attach cumulative bucket series; the `le` labels become the y axis. The
    step is pinned to the query's window, so an `increase()` count is neither
    split across nor repeated inside the cells it is drawn into."""
    for ref_id, expression in zip(QUERY_REFERENCE_IDS, expressions):
        panel.with_target(
            query(expression, "{{le}}", ref_id, interval=interval).format(
                prometheus_model.PromQueryFormat.HEATMAP
            )
        )
    return panel


def state_mappings(levels: dict[int, tuple[str, str]]) -> dashboard_model.DynamicConfigValue:
    """The `mappings` property, per field: each state collapses a label switch
    to a number, and only that field's own table can name it back correctly."""
    return dashboard_model.DynamicConfigValue(
        id_val="mappings",
        value=[
            dashboard_model.ValueMap(
                options={
                    str(level): dashboard_model.ValueMappingResult(text=text, color=color)
                    for level, (text, color) in levels.items()
                }
            )
        ],
    )


def state_strip() -> stat.Panel:
    """One wide light bar, one field per ordinal state: the solid background
    colour is the at-a-glance reading, the mapped word is the confirmation.
    Wide layout is off, so Grafana stacks name above value instead of setting
    them side by side, and both sizes are set explicitly because the panel's
    fit-to-box heuristic shrinks them to unreadable at five fields wide. No
    title: the five field names are themselves the reading, and a label above
    them would restate what they already say."""
    panel = (
        stat.Panel()
        .title("")
        .unit(units.Short)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(GRID_WIDTH)
        .height(STRIP_HEIGHT)
        .reduce_options(panel_options.ReduceDataOptions().calcs(["lastNotNull"]))
        .graph_mode(common.BigValueGraphMode.NONE)
        .color_mode(common.BigValueColorMode.BACKGROUND_SOLID)
        .justify_mode(common.BigValueJustifyMode.CENTER)
        .text_mode(common.BigValueTextMode.VALUE_AND_NAME)
        .wide_layout(False)
        .text(
            panel_options.VizTextDisplayOptions()
            .title_size(STATE_LABEL_SIZE)
            .value_size(STATE_VALUE_SIZE)
        )
    )
    for ref_id, (name, expression, _) in zip(QUERY_REFERENCE_IDS, STRIP_FIELDS):
        panel.with_target(query(expression, name, ref_id))
    for name, _, levels in STRIP_FIELDS:
        panel = panel.override_by_name(name, [state_mappings(levels)])
    return panel


def colored_thresholds(steps: list[tuple[float | None, str]]) -> dashboard.ThresholdsConfig:
    return (
        dashboard.ThresholdsConfig()
        .mode(dashboard_model.ThresholdsMode.ABSOLUTE)
        .steps([dashboard_model.Threshold(value=value, color=color) for value, color in steps])
    )


def card(
    title: str,
    unit: str,
    expression: str,
    *,
    sparkline: bool = True,
    width: int = CARD_WIDTH,
    interval: str | None = None,
    description: str | None = None,
) -> stat.Panel:
    """Cockpit reading: a big value `width` columns wide, with a spark line where
    the shape matters more than the exact number. The description names how the
    value was obtained when the title's window alone does not."""
    panel = (
        stat.Panel()
        .title(title)
        .unit(unit)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(width)
        .height(CARD_HEIGHT)
        .reduce_options(panel_options.ReduceDataOptions().calcs(["lastNotNull"]))
        .graph_mode(common.BigValueGraphMode.LINE if sparkline else common.BigValueGraphMode.NONE)
        .color_mode(common.BigValueColorMode.NONE)
        .with_target(query(expression, "recent", interval=interval))
    )
    if description is not None:
        panel.description(description)
    return panel


def scheduler_live() -> stat.Panel:
    """Whether a request is prefilling or decoding right now, kept up in the
    cockpit row because that question is asked in seconds and the answer decays
    just as fast: the scheduler's own counts live in the internals row, a scroll
    away. The gauges are instantaneous and Grafana's finest step is 5s, so the
    query takes each step's widest occupancy rather than a bare sample. No title:
    the two field names say which stage each value belongs to."""
    return (
        stat.Panel()
        .title("")
        .unit(units.Short)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(CARD_WIDTH_COMPACT)
        .height(CARD_HEIGHT)
        .reduce_options(panel_options.ReduceDataOptions().calcs(["lastNotNull"]))
        .graph_mode(common.BigValueGraphMode.LINE)
        .color_mode(common.BigValueColorMode.NONE)
        .with_target(
            query(
                splash.scheduler_occupancy(splash.SCHEDULER_DECODING), "decoding", "A", interval=SCHEDULER_INTERVAL
            )
        )
        .with_target(
            query(
                splash.scheduler_occupancy(splash.SCHEDULER_PREFILLING), "prefilling", "B", interval=SCHEDULER_INTERVAL
            )
        )
    )


def scheduler_states() -> stat.Panel:
    """The scheduler's three live counts in one panel: numbers are the reading,
    so no spark line and no colour beyond the value itself. The step is the
    cockpit's 5s rather than an auto one: with no spark line the number shown *is*
    the query's last point, so the step is what bounds how stale it can be, and an
    auto step over an hour would leave it a minute behind the scheduler. Each
    point is the window's widest reading, as the cockpit's stage panel does it,
    so a queue that filled and drained between scrapes still shows."""
    panel = (
        stat.Panel()
        .title("Scheduler")
        .unit(units.Short)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(FULL_WIDTH)
        .height(MINOR_CHART_HEIGHT)
        .reduce_options(panel_options.ReduceDataOptions().calcs(["lastNotNull"]))
        .graph_mode(common.BigValueGraphMode.NONE)
        .color_mode(common.BigValueColorMode.NONE)
    )
    for ref_id, (metric, name) in zip(
        QUERY_REFERENCE_IDS,
        (
            (splash.SCHEDULER_QUEUED, "queued"),
            (splash.SCHEDULER_PREFILLING, "prefilling"),
            (splash.SCHEDULER_DECODING, "decoding"),
        ),
    ):
        panel.with_target(query(splash.scheduler_occupancy(metric), name, ref_id, interval=SCHEDULER_INTERVAL))
    return panel


def chart(
    title: str,
    description: str,
    unit: str,
    *,
    legend_stats: tuple[str, ...] = (),
    height: int = CHART_HEIGHT,
    floor_at_zero: bool = True,
) -> timeseries.Panel:
    """A trend across the panel's width. `floor_at_zero` stays on for rates,
    where a flat baseline is a reading, and off for levels, where the baseline
    is dead space above the dynamic range."""
    panel = (
        timeseries.Panel()
        .title(title)
        .description(description)
        .unit(unit)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(FULL_WIDTH)
        .height(height)
        .legend(table_legend(*legend_stats))
        .draw_style(common.GraphDrawStyle.LINE)
        .line_width(1)
        .fill_opacity(0)
    )
    if floor_at_zero:
        panel.min(0)
    return panel


def table_legend(*calcs: str) -> panel_options.VizLegendOptions:
    """Legend as a table under the plot; each calc adds a stat column beside
    the series names."""
    return (
        panel_options.VizLegendOptions()
        .display_mode(common.LegendDisplayMode.TABLE)
        .placement(common.LegendPlacement.BOTTOM)
        .show_legend(True)
        .calcs(list(calcs))
    )


def line_pattern(style: common.LineStyle) -> list[dashboard_model.DynamicConfigValue]:
    """One override property: a line pattern, for series colour cannot separate
    from their neighbours."""
    return [dashboard_model.DynamicConfigValue(id_val="custom.lineStyle", value=style)]


def linear_interpolation() -> list[dashboard_model.DynamicConfigValue]:
    """One override property: interpolate as a line. Blocks are drawn where a
    point summarises a window the step does not overlap -- a panel whose step
    is pinned to its window -- because a line would invent a slope through a
    span the point does not describe; a moving average, or a window that slides
    over the next point's window, has no such span to hide behind and keeps a
    line."""
    return [dashboard_model.DynamicConfigValue(id_val="custom.lineInterpolation", value=common.LineInterpolation.LINEAR)]


def filled(fill_opacity: float) -> list[dashboard_model.DynamicConfigValue]:
    """One override property: paint the area under a series. Panels here keep
    their lines unfilled, so a filled series is the one thing on the plot meant
    to be read as an area rather than a line."""
    return [dashboard_model.DynamicConfigValue(id_val="custom.fillOpacity", value=fill_opacity)]


def right_axis(unit: str, line_style: common.LineStyle | None = None) -> list[dashboard_model.DynamicConfigValue]:
    """A series measured on a different scale than the left axis: its own axis and
    unit, and a pattern only where it needs one to stop being read as its
    neighbour -- the two shares here are told apart by the ema being dashed."""
    properties = [
        dashboard_model.DynamicConfigValue(id_val="custom.axisPlacement", value=common.AxisPlacement.RIGHT),
        dashboard_model.DynamicConfigValue(id_val="unit", value=unit),
    ]
    if line_style is not None:
        properties += line_pattern(line_style)
    return properties


def stacked_group(group: str, fill_opacity: float) -> list[dashboard_model.DynamicConfigValue]:
    """Join the matched fields into one named stack: only the fields the matcher
    selects are stacked, so a series on its own scale stays put, and the top edge
    of the stack is the sum of its members -- for memory, the whole budget the
    server sees at once instead of two levels compared by eye."""
    return [
        dashboard_model.DynamicConfigValue(
            id_val="custom.stacking",
            value=common.StackingConfig(mode=common.StackingMode.NORMAL, group=group),
        ),
        *filled(fill_opacity),
    ]


def drawn_as_bars() -> list[dashboard_model.DynamicConfigValue]:
    """Draw a counter as bars: a denial happens at a moment, and a line joining
    it back down to zero reads as a level that was held."""
    return [
        dashboard_model.DynamicConfigValue(id_val="custom.drawStyle", value=common.GraphDrawStyle.BARS)
    ]


def distribution(title: str, description: str, value_name: str = REQUEST_COUNT_UNIT) -> heatmap.Panel:
    """A histogram's `le` labels are the upper bound of each bucket -- `le="0.005"`
    counts samples of 5 ms or less -- and they are cumulative, so the y axis reads
    as a CDF. A cell counts the samples that landed at or below its bound during
    one step, so the cell's unit and the y axis's unit are deliberately different:
    a count is not a duration, and a bucket bound is not a rate. `rows_frame.value`
    is the name given to that count, so the tooltip says what was counted instead
    of borrowing the label's name."""
    return (
        heatmap.Panel()
        .title(title)
        .description(description)
        .unit(value_name)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(FULL_WIDTH)
        .height(CHART_HEIGHT)
        .max_data_points(HEATMAP_MAX_DATA_POINTS)
        .cell_values(heatmap.CellValues().unit(value_name).decimals(0))
        .rows_frame(
            heatmap.RowsHeatmapOptions().value(value_name).layout(common.HeatmapCellLayout.LE)
        )
        .y_axis(heatmap.YAxisConfig().unit(units.Seconds).axis_label("Bucket upper bound"))
        .color(
            heatmap.HeatmapColorOptions()
            .mode(heatmap_model.HeatmapColorMode.SCHEME)
            .scheme(HEATMAP_SCHEME)
            .steps(10)
        )
        .show_legend()
    )


def overview_states_and_cards() -> list:
    """The strip's colour is the at-a-glance state; the cards are the numbers
    that answer "what is it doing right now", each windowed as wide as its
    statistic needs: bursts stay at 20s, ratios are amortized over 30m. The
    three single-number cards give up a column each to the live scheduler panel,
    whose answer decays in seconds and so gets Grafana's finest step."""
    return [
        state_strip(),
        card(
            f"Decode tok/s ({BURST_INTERVAL})",
            TOKENS_PER_SECOND_UNIT,
            splash.average_tokens_per_wall_second(
                splash.DECODE_OUTPUT_TOKENS_TOTAL,
                splash.DECODE_WALL_MILLISECONDS_TOTAL,
            ),
            interval=BURST_INTERVAL,
            description="tokens per wall-clock second spent decoding",
        ),
        card(
            f"Prefill tok/s ({BURST_INTERVAL})",
            TOKENS_PER_SECOND_UNIT,
            splash.average_tokens_per_wall_second(
                splash.PREFILL_INPUT_TOKENS_TOTAL,
                splash.PREFILL_WALL_MILLISECONDS_TOTAL,
            ),
            interval=BURST_INTERVAL,
            description="tokens per wall-clock second spent prefilling",
        ),
        card(
            f"Acceptance ({splash.AMORTIZED_WINDOW_LABEL})",
            units.PercentUnit,
            splash.amortized_acceptance_rate(),
            interval=AMORTIZED_INTERVAL,
            description="accepted draft tokens over drafted tokens",
        )
        .min(0)
        .max(1)
        .thresholds(colored_thresholds(ACCEPTANCE_STEPS))
        .color_mode(common.BigValueColorMode.VALUE),
        card(
            f"Reuse ({splash.AMORTIZED_WINDOW_LABEL})",
            units.PercentUnit,
            splash.prefix_reuse_share(),
            sparkline=False,
            width=CARD_WIDTH_COMPACT,
            interval=AMORTIZED_INTERVAL,
            description="prompt tokens taken from the KV cache rather than recomputed",
        ),
        card(
            f"TTFT p99 ({splash.AMORTIZED_WINDOW_LABEL})",
            units.Milliseconds,
            splash.milliseconds(splash.quantile(0.99, splash.HTTP_TTFT_SECONDS, splash.AMORTIZED_WINDOW)),
            width=CARD_WIDTH_COMPACT,
            interval=AMORTIZED_INTERVAL,
            description="histogram, not the server gauge: the gauge's percentile "
            "covers its last 4096 requests, hours of traffic here",
        )
        .min(0)
        .max(20_000)
        .thresholds(colored_thresholds(TTFT_STEPS))
        .color_mode(common.BigValueColorMode.VALUE),
        card("ITL p95", units.Milliseconds, splash.gauge(splash.ITL_P95_MILLISECONDS), width=CARD_WIDTH_COMPACT)
        .min(0)
        .max(100)
        .thresholds(colored_thresholds(ITL_STEPS))
        .color_mode(common.BigValueColorMode.VALUE),
        scheduler_live(),
    ]


def percentiles(
    histogram_seconds: str, window: str, *, as_milliseconds: bool
) -> list[tuple[str, str]]:
    """The p50/p90/p99 triple, each legend naming its window. A percentile is
    only worth reading where the window holds enough samples to be one, so the
    window is part of what the line means: request histograms get a wide one
    because they take one sample per request, token histograms can keep a
    narrow one because every emitted token is a sample."""
    label = window.strip("[]")
    return [
        (
            splash.milliseconds(splash.quantile(fraction, histogram_seconds, window))
            if as_milliseconds
            else splash.quantile(fraction, histogram_seconds, window),
            f"p{name} ({label})",
        )
        for fraction, name in ((0.5, "50"), (0.9, "90"), (0.99, "99"))
    ]


def latency_charts() -> list:
    """Where a prompt's waiting time is spent, one chart per stage."""
    return [
        with_series(
            chart(
                "Request traffic",
                "Submitted, completed, failed and cancelled requests per minute, taken "
                "as each minute's own counter delta: `rate()` extrapolates from the "
                "counter's last two samples, so a lone request in a minute could read as "
                "0.5 or 2, while `increase()` counts it. The window and the step are both "
                "1m, so the minutes the points cover do not overlap.",
                units.RequestsPerMinute,
                height=CHART_HEIGHT,
            ),
            (splash.counter_increase(splash.REQUESTS_SUBMITTED_TOTAL), "submitted"),
            (splash.counter_increase(splash.REQUESTS_COMPLETED_TOTAL), "completed"),
            (splash.counter_increase(splash.REQUESTS_FAILED_TOTAL), "failed"),
            (splash.counter_increase(splash.REQUESTS_CANCELLED_TOTAL), "cancelled"),
            interval=PER_MINUTE_INTERVAL,
        )
        # Window equals step, so each point summarises a disjoint minute: a line
        # would invent a slope through minutes the server never traversed.
        .line_interpolation(common.LineInterpolation.STEP_BEFORE),
        with_series(
            chart(
                "Request duration",
                "End-to-end HTTP duration from splash_http_request_seconds buckets. "
                "The percentiles are sampled over 10m because the histogram takes "
                "one sample per request: a minute of it would usually hold a single "
                "request, and a lone slow one would then read as p50, p90 and p99 all "
                "at once.",
                units.Seconds,
                height=CHART_HEIGHT,
            ),
            *percentiles(splash.HTTP_REQUEST_SECONDS, splash.LATENCY_SAMPLE_WINDOW, as_milliseconds=False),
            (
                splash.average_seconds(splash.HTTP_REQUEST_SECONDS, splash.LATENCY_SAMPLE_WINDOW),
                "mean (10m)",
            ),
        ),
        with_series(
            chart(
                "Time to first token",
                "TTFT percentiles over 10m, with the server's own p95 gauge for "
                "comparison: the gauge percentiles its last 4096 requests, so it moves "
                "slowly and hides a stall that the histogram shows immediately.",
                units.Milliseconds,
                height=CHART_HEIGHT,
            ),
            *percentiles(splash.HTTP_TTFT_SECONDS, splash.LATENCY_SAMPLE_WINDOW, as_milliseconds=True),
            (splash.gauge(splash.TTFT_P95_MILLISECONDS), "p95 (server gauge)"),
        ),
        with_series(
            chart(
                "Output interval",
                "Inter-token latency from splash_output_interval_seconds buckets; every "
                "emitted token is a sample, so a minute already holds thousands of them.",
                units.Milliseconds,
                height=CHART_HEIGHT,
            ),
            *percentiles(splash.OUTPUT_INTERVAL_SECONDS, splash.ONE_MINUTE, as_milliseconds=True),
            (splash.gauge(splash.ITL_P95_MILLISECONDS), "p95 (server gauge)"),
        ),
        with_series(
            chart(
                "Decode cost per token",
                "Wall-clock milliseconds per emitted token, plus the stage wall clocks.",
                units.Milliseconds,
                height=CHART_HEIGHT,
            ),
            (splash.milliseconds_per_output_token(), "ms per token"),
            (splash.counter_rate(splash.DECODE_WALL_MILLISECONDS_TOTAL), "decode wall"),
            (splash.counter_rate(splash.PREFILL_WALL_MILLISECONDS_TOTAL), "prefill wall"),
        ),
        with_series(
            chart(
                "Speculative decoding",
                "Drafted versus accepted tokens and the draft context rows materialised. "
                "The acceptance ratio itself lives on the throughput chart.",
                units.Short,
                height=CHART_HEIGHT,
            ),
            (splash.counter_rate(splash.DRAFTED_TOKENS_TOTAL), "drafted"),
            (splash.counter_rate(splash.ACCEPTED_DRAFT_TOKENS_TOTAL), "accepted"),
            (splash.counter_rate(splash.DRAFT_CONTEXT_ROWS_TOTAL), "context rows"),
        ),
    ]


def overview_charts() -> list:
    """A two-by-two grid, one scale per chart: prefill runs several times faster
    than decode on this machine, so sharing a left axis would flatten decode to
    a baseline, which is the reading the cockpit charts exist to give."""
    return [
        with_series(
            chart(
                "Decode throughput & acceptance",
                "Decode tokens per wall-clock second over 20s, drawn as steps because "
                "each point summarises the window behind it; the dashed ema is the "
                "trend, and acceptance is drawn on its own right axis so a decode "
                "dip is read against the drafting that caused it.",
                TOKENS_PER_SECOND_UNIT,
                legend_stats=OVERVIEW_STATS,
            ),
            (
                splash.average_tokens_per_wall_second(
                    splash.DECODE_OUTPUT_TOKENS_TOTAL,
                    splash.DECODE_WALL_MILLISECONDS_TOTAL,
                ),
                "decode (20s)",
            ),
            (
                splash.smoothed_throughput(
                    splash.DECODE_OUTPUT_TOKENS_TOTAL,
                    splash.DECODE_WALL_MILLISECONDS_TOTAL,
                ),
                DECODE_EMA_LEGEND,
            ),
            interval=BURST_INTERVAL,
        )
        .line_interpolation(common.LineInterpolation.STEP_BEFORE)
        .with_target(
            query(splash.smoothed_acceptance_rate(), ACCEPTANCE_EMA_LEGEND, "C", interval=ACCEPTANCE_INTERVAL)
        )
        .override_by_name(DECODE_EMA_LEGEND, line_pattern(DASHED_LINE) + linear_interpolation())
        .override_by_name(ACCEPTANCE_EMA_LEGEND, right_axis(units.PercentUnit, DASHED_LINE)),
        with_series(
            chart(
                "Prefill throughput",
                "Prompt tokens per wall-clock second spent prefilling, over 20s. "
                "A refill of a whole prefix shows here as a spike that lasts as long "
                "as the prompt is long. The dotted band on the right axis is the "
                "counter's own per-minute total: how much prompt data arrived, which "
                "the ratio only reveals once the stage's wall clock is divided out.",
                TOKENS_PER_SECOND_UNIT,
                legend_stats=OVERVIEW_STATS,
            ),
            (
                splash.average_tokens_per_wall_second(
                    splash.PREFILL_INPUT_TOKENS_TOTAL,
                    splash.PREFILL_WALL_MILLISECONDS_TOTAL,
                ),
                "prefill (20s)",
            ),
            (
                splash.smoothed_throughput(
                    splash.PREFILL_INPUT_TOKENS_TOTAL,
                    splash.PREFILL_WALL_MILLISECONDS_TOTAL,
                ),
                PREFILL_EMA_LEGEND,
            ),
            interval=BURST_INTERVAL,
        )
        .line_interpolation(common.LineInterpolation.STEP_BEFORE)
        .with_target(
            query(
                splash.counter_increase(splash.PREFILL_INPUT_TOKENS_TOTAL),
                PREFILL_VOLUME_LEGEND,
                "C",
                interval=PER_MINUTE_INTERVAL,
            )
        )
        .override_by_name(PREFILL_EMA_LEGEND, line_pattern(DASHED_LINE) + linear_interpolation())
        .override_by_name(
            PREFILL_VOLUME_LEGEND,
            right_axis(TOKEN_COUNT_UNIT, DOTTED_LINE) + filled(BACKGROUND_FILL_OPACITY),
        ),
        with_series(
            chart(
                "Prefix reuse",
                "Mean prefix tokens one request took from the KV cache, minute by "
                "minute: a tokens-per-minute count grew with however many turns went "
                "through even when every turn reused the same prefix, so the denominator "
                "is the engine's own request counter -- `cache_hits` + `cache_cold_misses`, "
                "one of which increments per admitted request. One minute wide and drawn "
                "as blocks, so a divergence keeps its own turn instead of being averaged "
                "into its neighbours; a gap is a minute that asked nothing, a zero a turn "
                "that recomputed everything. The right axis carries that share twice: as "
                "one-minute blocks, and ema-smoothed over 20s windows so a divergence "
                "starts at the turn it happened in; the 30m reading lives on the Reuse card.",
                TOKEN_COUNT_UNIT,
                legend_stats=OVERVIEW_STATS,
            ),
            (splash.reused_tokens_per_request(), REUSED_PER_REQUEST_LEGEND),
            (splash.prefix_reuse_share(splash.ONE_MINUTE), REUSE_SHARE_LEGEND),
            interval=PER_MINUTE_INTERVAL,
        )
        .line_interpolation(common.LineInterpolation.STEP_BEFORE)
        .with_target(
            query(
                splash.smoothed_reuse_share(),
                REUSE_SHARE_EMA_LEGEND,
                "C",
                interval=REUSE_EMA_INTERVAL,
            )
        )
        .override_by_name(REUSE_SHARE_LEGEND, right_axis(units.PercentUnit))
        .override_by_name(
            REUSE_SHARE_EMA_LEGEND,
            right_axis(units.PercentUnit, DASHED_LINE) + linear_interpolation(),
        ),
        with_series(
            chart(
                "Unified memory",
                "The ceiling and the live footprint are drawn, not derived: limit "
                "minus current is not the headroom the server reports. `current` and "
                "the reported `headroom` are stacked into one group, so the top of the "
                "band is the whole budget the server sees at that moment; `peak` is dashed "
                "because it is a high-water mark rather than a level, and a denied "
                "reservation is drawn as a bar on its own axis because it happens at a "
                "moment rather than being held.",
                units.BytesIEC,
                legend_stats=OVERVIEW_STATS,
                floor_at_zero=False,
            ),
            (splash.gauge(splash.MEMORY_LIMIT_BYTES), MEMORY_LIMIT_LEGEND),
            (splash.gauge(splash.MEMORY_CURRENT_BYTES), MEMORY_CURRENT_LEGEND),
            (splash.gauge(splash.MEMORY_HEADROOM_BYTES), MEMORY_HEADROOM_LEGEND),
            (splash.gauge(splash.MEMORY_PEAK_BYTES), MEMORY_PEAK_LEGEND),
        )
        .with_target(
            query(
                splash.counter_increase(splash.MEMORY_DENIED_RESERVATIONS_TOTAL), DENIED_RESERVATIONS_LEGEND, "E"
            )
        )
        .override_by_regexp(
            MEMORY_STACK_PATTERN, stacked_group(MEMORY_STACK_GROUP, STACK_FILL_OPACITY)
        )
        .override_by_name(MEMORY_PEAK_LEGEND, line_pattern(DASHED_LINE))
        .override_by_name(
            DENIED_RESERVATIONS_LEGEND, right_axis(units.Short, DOTTED_EDGE) + drawn_as_bars()
        ),
    ]


def internals_charts() -> list:
    """How the engine spends its bookkeeping: queues, cache reuse, allocator
    work, footprint. Shorter than the cockpit charts because each answers a
    narrower question."""
    return [
        scheduler_states(),
        with_series(
            chart(
                "Prefix work removed",
                "Prefix tokens reused from the KV cache and tokens whose KV was read "
                "from blocks another request had already computed, counted per minute: "
                "both arrive with a request rather than as a rate. They are per token, "
                "which is why the per-request hit and miss counters are not plotted: a "
                "compaction that matches only the system prompt still counts as a hit.",
                TOKEN_COUNT_UNIT,
                height=MINOR_CHART_HEIGHT,
            ),
            (splash.counter_increase(splash.CACHE_REUSED_TOKENS_TOTAL), REUSED_TOKENS_LEGEND),
            (
                splash.counter_increase(splash.CACHE_DEDUPLICATED_KV_TOKENS_TOTAL),
                DEDUPLICATED_TOKENS_LEGEND,
            ),
            interval=PER_MINUTE_INTERVAL,
        )
        .line_interpolation(common.LineInterpolation.STEP_BEFORE),
        with_series(
            chart(
                "KV page & extent churn",
                "Maintenance work on the KV allocator: moves, allocations, compactions, releases.",
                units.Short,
                height=MINOR_CHART_HEIGHT,
            ),
            (splash.counter_rate(splash.KV_PAGES_MOVED_TOTAL), "pages moved"),
            (splash.counter_rate(splash.KV_EXTENT_ALLOCATIONS_TOTAL), "allocations"),
            (splash.counter_rate(splash.KV_EXTENT_COMPACTIONS_TOTAL), "compactions"),
            (splash.counter_rate(splash.KV_EXTENT_RELEASES_TOTAL), "releases"),
        ),
        with_series(
            chart(
                "State store churn",
                "Published, evicted and live entries in the shared state store.",
                units.Short,
                height=MINOR_CHART_HEIGHT,
            ),
            (splash.counter_rate(splash.STATE_PUBLICATIONS_TOTAL), "publications"),
            (splash.counter_rate(splash.STATE_EVICTIONS_TOTAL), "evictions"),
            (splash.counter_rate(splash.STATE_IN_USE_EVICTIONS_TOTAL), "in-use evictions"),
        ),
        with_series(
            chart(
                "Admission control & capacity",
                "Requests waiting on admission or scheduling, plus capacity denials "
                "and scheduler batch counters. `waiting` is the aggregate of five "
                "queue gauges, so it can be non-zero while the scheduler's own "
                "queued count reads zero.",
                units.Short,
                height=MINOR_CHART_HEIGHT,
            ),
            (splash.queue_depth(), "waiting (aggregate)"),
            (splash.gauge(splash.ADMISSION_RESTORING), "restoring"),
            (splash.counter_rate(splash.CAPACITY_FAILURES_TOTAL), "capacity failures"),
            (splash.counter_rate(splash.MEMORY_DENIED_RESERVATIONS_TOTAL), DENIED_RESERVATIONS_LEGEND),
            (splash.counter_rate(splash.SCHEDULER_DECODE_BATCHES_TOTAL), "decode batches"),
            (splash.counter_rate(splash.SCHEDULER_PREFILL_BATCHES_TOTAL), "prefill batches"),
        ),
        with_series(
            chart(
                "Cache & disk footprint",
                "Bytes held by the KV allocator and the disk cache against their ceilings.",
                units.BytesIEC,
                height=MINOR_CHART_HEIGHT,
                floor_at_zero=False,
            ),
            (splash.gauge(splash.KV_ALLOCATED_BYTES), "kv allocated"),
            (splash.gauge(splash.KV_RECLAIMABLE_BYTES), "kv reclaimable"),
            (splash.gauge(splash.DISK_USED_BYTES), "disk used"),
            (splash.gauge(splash.DISK_LIMIT_BYTES), "disk limit"),
        ),
    ]


def distribution_panels() -> list:
    return [
        with_distributions(
            distribution(
                "Request duration buckets",
                "Rows are the histogram's `le` upper bounds, cumulative in Prometheus "
                "so the axis reads as a CDF; a cell counts the requests that fell at "
                "or below that bound in its 1m step, so one slow request is one cell "
                "rather than a shade of a rate.",
            ),
            splash.bucket_counts(splash.HTTP_REQUEST_SECONDS),
        ),
        with_distributions(
            distribution(
                "Time to first token buckets",
                "TTFT distribution, one request per cell: at a request a minute the "
                "counts are small, and a stalled request shows as its own cell.",
            ),
            splash.bucket_counts(splash.HTTP_TTFT_SECONDS),
        ),
        with_distributions(
            distribution(
                "Output interval buckets",
                "Inter-token intervals: thousands land in a step, so the counts here "
                "are dense, and nearly every one sits in the 50ms bucket, which shows "
                "as one band.",
                value_name=INTERVAL_COUNT_UNIT,
            ),
            splash.bucket_counts(splash.OUTPUT_INTERVAL_SECONDS),
        ),
        with_distributions(
            distribution(
                "Pre-processing buckets",
                "Preparation, tokenization, template and grammar summed into one distribution.",
            ),
            splash.pre_processing_bucket_counts(),
        ),
    ]


def overview_panels() -> list:
    """The readings the dashboard leads with, emitted before the first row so
    they belong to no row: nothing can collapse them away, and sitting at the
    top is what marks them as the overview -- no label is needed."""
    return overview_states_and_cards() + overview_charts()


def detail_rows() -> list[tuple[str, list]]:
    """Rows below the overview each answer a narrower question and are meant
    to be scrolled to."""
    return [
        ("Latency & request traffic", latency_charts()),
        ("Engine internals", internals_charts()),
        ("Distributions", distribution_panels()),
    ]


def build_dashboard() -> dashboard.Dashboard:
    builder = (
        dashboard.Dashboard("Splash LLM inference server (SDK)")
        .uid("splash-llm-inference-sdk")
        .tags(["splash", "llm-inference", "generated"])
        # Faster than the 2s scrape that settles new samples: a burst should
        # appear within a few seconds, not after a minute.
        .refresh("5s")
        # 30m and 1h amortized readings need a range wider than their own window
        # before they show a trend rather than a single flat line.
        .time("now-1h", "now")
        .timezone("browser")
        .tooltip(dashboard_model.DashboardCursorSync.CROSSHAIR)
    )

    next_id = FIRST_PANEL_ID
    for panel in overview_panels():
        builder.with_panel(panel.id(next_id))
        next_id += 1
    for row_title, panels in detail_rows():
        builder.with_row(dashboard.Row(row_title).id(next_id))
        next_id += 1
        for panel in panels:
            builder.with_panel(panel.id(next_id))
            next_id += 1
    return builder


def main() -> None:
    encoded_dashboard = JSONEncoder(sort_keys=True, indent=2).encode(build_dashboard().build())
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(f"{encoded_dashboard}\n", encoding="utf-8")


if __name__ == "__main__":
    main()
