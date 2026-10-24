"""Generates the Grafana dashboard for the Splash LLM inference server.

Writes the dashboard JSON to `target/`. `mise run build-splash` generates it,
`mise run deploy` also copies every generated JSON into Grafana's `dashboard-storage`
directory for import.
"""

from pathlib import Path

from grafana_foundation_sdk.builders import barchart, dashboard, gauge, heatmap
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
QUERY_REFERENCE_IDS = "ABCDE"

# Grafana's unit registry has no token/sec entry; an unrecognised unit id is
# used verbatim as the value's suffix, so token rates can name their own unit.
TOKENS_PER_SECOND_UNIT = "tok/s"

# Stat columns of the legend table, named after Grafana's reduce operations:
# they state a rate's range as numbers instead of leaving it to be eyeballed.
RANGE_STATS = ("min", "max")

FULL_WIDTH = 12
HALF_WIDTH = 6
CHART_HEIGHT = 8
SIGNAL_HEIGHT = 4
FIRST_PANEL_ID = 1

GREEN, YELLOW, RED = "green", "yellow", "red"

TTFT_STEPS = [(None, GREEN), (2_000, YELLOW), (8_000, RED)]
ITL_STEPS = [(None, GREEN), (25, YELLOW), (50, RED)]
ACCEPTANCE_STEPS = [(None, RED), (0.25, YELLOW), (0.5, GREEN)]
QUEUE_STEPS = [(None, GREEN), (5, YELLOW), (15, RED)]

# State gauges that arrive as a number standing in for a label: each level names
# itself and keeps the colour its threshold would have implied.
READINESS_LEVELS = {0: ("not ready", RED), 1: ("ready", GREEN)}
METAL_HEALTH_LEVELS = {0: ("unhealthy", RED), 1: ("healthy", GREEN)}
THERMAL_STATE_LEVELS = {0: ("nominal", GREEN), 1: ("fair", YELLOW), 2: ("serious", RED), 3: ("critical", RED)}
MEMORY_PRESSURE_LEVELS = {0: ("normal", GREEN), 1: ("warning", YELLOW), 2: ("critical", RED)}

# Smoothed series are drawn dashed, and their legend names are shared with the
# field overrides that style them so label and style cannot drift apart.
PREFILL_EMA_LEGEND = f"prefill (EMA {splash.SMOOTHING_ALPHA})"
DECODE_EMA_LEGEND = f"decode (EMA {splash.SMOOTHING_ALPHA})"
ACCEPTANCE_EMA_LEGEND = f"acceptance rate (EMA {splash.SMOOTHING_ALPHA})"
ACCEPTANCE_WINDOW_LEGEND = f"acceptance rate ({splash.ACCEPTANCE_WINDOW_SECONDS}s)"
DASHED_LINE = common.LineStyle(fill="dash", dash=[10, 10])
DOTTED_LINE = common.LineStyle(fill="dot", dash=[1, 4])


def query(expression: str, legend: str, ref_id: str = "A") -> prometheus.Dataquery:
    return prometheus.Dataquery().expr(expression).legend_format(legend).ref_id(ref_id)


def with_series(panel, *series_specs: tuple[str, str]):
    """Attach each (expression, legend) pair with the next free refId."""
    for ref_id, (expression, legend) in zip(QUERY_REFERENCE_IDS, series_specs):
        panel.with_target(query(expression, legend, ref_id))
    return panel


def with_distributions(panel, *expressions: str):
    """Attach cumulative bucket series; the `le` labels become the y axis."""
    for ref_id, expression in zip(QUERY_REFERENCE_IDS, expressions):
        panel.with_target(
            query(expression, "{{le}}", ref_id).format(prometheus_model.PromQueryFormat.HEATMAP)
        )
    return panel


def state_gauge(title: str, expression: str, levels: dict[int, tuple[str, str]]) -> gauge.Panel:
    """A state that arrives as a number: value mappings replace the number with
    the level's name, and the threshold steps are derived from the same table
    so colour and text cannot drift apart."""
    ordered = sorted(levels.items())
    steps = [(None, ordered[0][1][1])] + [(level, color) for level, (_, color) in ordered[1:]]
    return (
        instrument(title, units.Short, expression)
        .min(0)
        .max(ordered[-1][0])
        .thresholds(colored_thresholds(steps))
        .mappings(
            [
                dashboard_model.ValueMap(
                    options={
                        str(level): dashboard_model.ValueMappingResult(text=text, color=color)
                        for level, (text, color) in levels.items()
                    }
                )
            ]
        )
    )


def colored_thresholds(steps: list[tuple[float | None, str]]) -> dashboard.ThresholdsConfig:
    return (
        dashboard.ThresholdsConfig()
        .mode(dashboard_model.ThresholdsMode.ABSOLUTE)
        .steps([dashboard_model.Threshold(value=value, color=color) for value, color in steps])
    )


def signal(title: str, unit: str, expression: str) -> stat.Panel:
    return (
        stat.Panel()
        .title(title)
        .unit(unit)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(HALF_WIDTH)
        .height(SIGNAL_HEIGHT)
        .reduce_options(panel_options.ReduceDataOptions().calcs(["lastNotNull"]))
        .graph_mode(common.BigValueGraphMode.NONE)
        .color_mode(common.BigValueColorMode.VALUE)
        .with_target(query(expression, "recent"))
    )


def trend(title: str, unit: str, expression: str) -> stat.Panel:
    """Big value plus a spark line: for sampled values with no natural scale."""
    return (
        stat.Panel()
        .title(title)
        .unit(unit)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(HALF_WIDTH)
        .height(SIGNAL_HEIGHT)
        .reduce_options(panel_options.ReduceDataOptions().calcs(["lastNotNull"]))
        .graph_mode(common.BigValueGraphMode.LINE)
        .color_mode(common.BigValueColorMode.NONE)
        .with_target(query(expression, "recent"))
    )


def instrument(title: str, unit: str, expression: str) -> gauge.Panel:
    return (
        gauge.Panel()
        .title(title)
        .unit(unit)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(HALF_WIDTH)
        .height(SIGNAL_HEIGHT)
        .reduce_options(panel_options.ReduceDataOptions().calcs(["lastNotNull"]))
        .with_target(query(expression, "recent"))
    )


def chart(title: str, description: str, unit: str, legend_stats: tuple[str, ...] = ()) -> timeseries.Panel:
    return (
        timeseries.Panel()
        .title(title)
        .description(description)
        .unit(unit)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(FULL_WIDTH)
        .height(CHART_HEIGHT)
        .min(0)
        .legend(table_legend(*legend_stats))
        .draw_style(common.GraphDrawStyle.LINE)
        .line_width(1)
        .fill_opacity(0)
    )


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


def right_axis_ratio(line_style: common.LineStyle) -> list[dashboard_model.DynamicConfigValue]:
    """Ratio series get their own axis and a fractional unit; the line pattern
    keeps them apart from the counts drawn on the left axis."""
    return [
        dashboard_model.DynamicConfigValue(id_val="custom.axisPlacement", value=common.AxisPlacement.RIGHT),
        dashboard_model.DynamicConfigValue(id_val="unit", value=units.PercentUnit),
        *line_pattern(line_style),
    ]


def distribution(title: str, description: str) -> heatmap.Panel:
    return (
        heatmap.Panel()
        .title(title)
        .description(description)
        .unit(units.Seconds)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(FULL_WIDTH)
        .height(CHART_HEIGHT)
        .rows_frame(
            heatmap.RowsHeatmapOptions().value("le").layout(common.HeatmapCellLayout.LE)
        )
        .y_axis(heatmap.YAxisConfig().unit(units.Seconds).axis_label("Bucket upper bound"))
        .color(
            heatmap.HeatmapColorOptions()
            .mode(heatmap_model.HeatmapColorMode.SCHEME)
            .scheme("Viridis")
            .steps(10)
        )
        .show_legend()
    )


def bucket_snapshot(title: str, description: str, expression: str) -> barchart.Panel:
    return (
        barchart.Panel()
        .title(title)
        .description(description)
        .unit(units.Short)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(FULL_WIDTH)
        .height(CHART_HEIGHT)
        .min(0)
        .stacking(common.StackingMode.NONE)
        .legend(table_legend())
        .with_target(
            query(expression, "le={{le}}")
            .format(prometheus_model.PromQueryFormat.TABLE)
            .query_type("instant")
        )
    )


def capacity_signals() -> list:
    return [
        trend("Prefill tokens/s since start", TOKENS_PER_SECOND_UNIT, splash.PREFILL_TOKENS_PER_SECOND),
        trend("Decode tokens/s since start", TOKENS_PER_SECOND_UNIT, splash.DECODE_TOKENS_PER_SECOND),
        instrument("TTFT p95", units.Milliseconds, splash.gauge(splash.TTFT_P95_MILLISECONDS))
        .min(0)
        .max(20_000)
        .thresholds(colored_thresholds(TTFT_STEPS)),
        instrument("ITL p95", units.Milliseconds, splash.gauge(splash.ITL_P95_MILLISECONDS))
        .min(0)
        .max(100)
        .thresholds(colored_thresholds(ITL_STEPS)),
        signal("KV cache hit ratio", units.PercentUnit, splash.cache_hit_ratio()),
        instrument("Draft acceptance ratio", units.PercentUnit, splash.gauge(splash.DRAFT_ACCEPTANCE_RATIO))
        .min(0)
        .max(1)
        .thresholds(colored_thresholds(ACCEPTANCE_STEPS)),
        instrument("Requests waiting", units.Short, splash.queue_depth())
        .min(0)
        .max(20)
        .thresholds(colored_thresholds(QUEUE_STEPS)),
        signal("Scheduler queued", units.Short, splash.gauge(splash.SCHEDULER_QUEUED)),
        signal("Scheduler prefilling", units.Short, splash.gauge(splash.SCHEDULER_PREFILLING)),
        signal("Scheduler decoding", units.Short, splash.gauge(splash.SCHEDULER_DECODING)),
        state_gauge("Memory pressure", splash.memory_pressure_level(), MEMORY_PRESSURE_LEVELS),
        state_gauge("Ready", splash.gauge(splash.READY), READINESS_LEVELS),
        state_gauge("Metal health", splash.gauge(splash.METAL_HEALTHY), METAL_HEALTH_LEVELS),
        state_gauge("Thermal state", splash.thermal_state_level(), THERMAL_STATE_LEVELS),
    ]


def request_traffic_charts() -> list:
    return [
        with_series(
            chart(
                "Request traffic",
                "Submitted, completed, failed and cancelled requests per minute.",
                units.RequestsPerSecond,
            ),
            (splash.counter_rate(splash.REQUESTS_SUBMITTED_TOTAL), "submitted"),
            (splash.counter_rate(splash.REQUESTS_COMPLETED_TOTAL), "completed"),
            (splash.counter_rate(splash.REQUESTS_FAILED_TOTAL), "failed"),
            (splash.counter_rate(splash.REQUESTS_CANCELLED_TOTAL), "cancelled"),
        ),
        with_series(
            chart(
                "Request duration",
                "End-to-end HTTP duration from splash_http_request_seconds buckets.",
                units.Seconds,
            ),
            (splash.quantile(0.5, splash.HTTP_REQUEST_SECONDS), "p50"),
            (splash.quantile(0.9, splash.HTTP_REQUEST_SECONDS), "p90"),
            (splash.quantile(0.99, splash.HTTP_REQUEST_SECONDS), "p99"),
            (splash.average_seconds(splash.HTTP_REQUEST_SECONDS), "mean"),
        ),
        with_series(
            chart(
                "Time to first token",
                "TTFT percentiles from the HTTP histogram, with the server's own p95 gauge for comparison.",
                units.Milliseconds,
            ),
            (splash.milliseconds(splash.quantile(0.5, splash.HTTP_TTFT_SECONDS)), "p50"),
            (splash.milliseconds(splash.quantile(0.9, splash.HTTP_TTFT_SECONDS)), "p90"),
            (splash.milliseconds(splash.quantile(0.99, splash.HTTP_TTFT_SECONDS)), "p99"),
            (splash.gauge(splash.TTFT_P95_MILLISECONDS), "p95 (server gauge)"),
        ),
        with_series(
            chart(
                "Output interval",
                "Inter-token latency from splash_output_interval_seconds buckets.",
                units.Milliseconds,
            ),
            (splash.milliseconds(splash.quantile(0.5, splash.OUTPUT_INTERVAL_SECONDS)), "p50"),
            (splash.milliseconds(splash.quantile(0.9, splash.OUTPUT_INTERVAL_SECONDS)), "p90"),
            (splash.milliseconds(splash.quantile(0.99, splash.OUTPUT_INTERVAL_SECONDS)), "p99"),
            (splash.gauge(splash.ITL_P95_MILLISECONDS), "p95 (server gauge)"),
        ),
    ]


def token_flow_charts() -> list:
    return [
        with_series(
            chart(
                "Token throughput",
                "Tokens per wall-clock second spent prefilling or decoding, over 20s, "
                "the dashed ema pair smoothing burst-to-burst jitter.",
                TOKENS_PER_SECOND_UNIT,
                legend_stats=RANGE_STATS,
            ),
            (
                splash.average_tokens_per_wall_second(
                    splash.PREFILL_INPUT_TOKENS_TOTAL,
                    splash.PREFILL_WALL_MILLISECONDS_TOTAL,
                ),
                "prefill (20s)",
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
                    splash.PREFILL_INPUT_TOKENS_TOTAL,
                    splash.PREFILL_WALL_MILLISECONDS_TOTAL,
                ),
                PREFILL_EMA_LEGEND,
            ),
            (
                splash.smoothed_throughput(
                    splash.DECODE_OUTPUT_TOKENS_TOTAL,
                    splash.DECODE_WALL_MILLISECONDS_TOTAL,
                ),
                DECODE_EMA_LEGEND,
            ),
        )
        .override_by_name(PREFILL_EMA_LEGEND, line_pattern(DASHED_LINE))
        .override_by_name(DECODE_EMA_LEGEND, line_pattern(DASHED_LINE)),
        with_series(
            chart(
                "KV cache reuse",
                "Tokens served from the KV cache versus the cold work they replaced.",
                units.Short,
            ),
            (splash.counter_rate(splash.CACHE_REUSED_TOKENS_TOTAL), "reused tokens"),
            (splash.counter_rate(splash.CACHE_DEDUPLICATED_KV_TOKENS_TOTAL), "deduplicated kv tokens"),
            (splash.counter_rate(splash.CACHE_COLD_MISSES_TOTAL), "cold misses"),
        ),
        with_series(
            chart(
                "Decode cost per token",
                "Wall-clock milliseconds per emitted token, plus the stage wall clocks.",
                units.Milliseconds,
            ),
            (splash.milliseconds_per_output_token(), "ms per token"),
            (splash.counter_rate(splash.DECODE_WALL_MILLISECONDS_TOTAL), "decode wall"),
            (splash.counter_rate(splash.PREFILL_WALL_MILLISECONDS_TOTAL), "prefill wall"),
        ),
        with_series(
            chart(
                "Speculative decoding",
                "Drafted versus accepted tokens and the draft context rows materialised, "
                "with the acceptance ratio on its own right axis.",
                units.Short,
            ),
            (splash.counter_rate(splash.DRAFTED_TOKENS_TOTAL), "drafted"),
            (splash.counter_rate(splash.ACCEPTED_DRAFT_TOKENS_TOTAL), "accepted"),
            (splash.counter_rate(splash.DRAFT_CONTEXT_ROWS_TOTAL), "context rows"),
            (splash.smoothed_acceptance_rate(), ACCEPTANCE_EMA_LEGEND),
            (splash.acceptance_rate(), ACCEPTANCE_WINDOW_LEGEND),
        )
        .override_by_name(ACCEPTANCE_EMA_LEGEND, right_axis_ratio(DASHED_LINE))
        .override_by_name(ACCEPTANCE_WINDOW_LEGEND, right_axis_ratio(DOTTED_LINE)),
    ]


def kv_and_admission_charts() -> list:
    return [
        with_series(
            chart(
                "Memory & KV footprint",
                "Process, KV cache and disk footprint of the inference server.",
                units.BytesIEC,
            ),
            (splash.gauge(splash.MEMORY_CURRENT_BYTES), "process"),
            (splash.gauge(splash.MEMORY_PEAK_BYTES), "process peak"),
            (splash.gauge(splash.KV_ALLOCATED_BYTES), "kv allocated"),
            (splash.gauge(splash.DISK_USED_BYTES), "disk used"),
        ),
        with_series(
            chart(
                "Memory ceiling & headroom",
                "The limit, the live footprint and the headroom the server reports. "
                "Limit minus current is not equal to the reported headroom, so both "
                "are drawn instead of deriving one from the other.",
                units.BytesIEC,
            ),
            (splash.gauge(splash.MEMORY_LIMIT_BYTES), "limit"),
            (splash.gauge(splash.MEMORY_CURRENT_BYTES), "current"),
            (splash.gauge(splash.MEMORY_HEADROOM_BYTES), "headroom"),
        ),
        with_series(
            chart(
                "KV page & extent churn",
                "Maintenance work on the KV allocator: moves, allocations, compactions, releases.",
                units.Short,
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
            ),
            (splash.counter_rate(splash.STATE_PUBLICATIONS_TOTAL), "publications"),
            (splash.counter_rate(splash.STATE_EVICTIONS_TOTAL), "evictions"),
            (splash.counter_rate(splash.STATE_IN_USE_EVICTIONS_TOTAL), "in-use evictions"),
        ),
        with_series(
            chart(
                "Admission control & capacity",
                "Requests waiting on admission, plus capacity denials and scheduler batches.",
                units.Short,
            ),
            (splash.queue_depth(), "waiting"),
            (splash.gauge(splash.ADMISSION_RESTORING), "restoring"),
            (splash.counter_rate(splash.CAPACITY_FAILURES_TOTAL), "capacity failures"),
            (splash.counter_rate(splash.MEMORY_DENIED_RESERVATIONS_TOTAL), "denied reservations"),
            (splash.counter_rate(splash.SCHEDULER_DECODE_BATCHES_TOTAL), "decode batches"),
            (splash.counter_rate(splash.SCHEDULER_PREFILL_BATCHES_TOTAL), "prefill batches"),
        ),
    ]


def histogram_panels() -> list:
    return [
        with_distributions(
            distribution(
                "Request duration buckets",
                "Cumulative `le` buckets over time; the y axis reads as a CDF.",
            ),
            splash.bucket_counts(splash.HTTP_REQUEST_SECONDS),
        ),
        with_distributions(
            distribution(
                "Time to first token buckets",
                "TTFT distribution; watch for the hot band migrating to larger buckets.",
            ),
            splash.bucket_counts(splash.HTTP_TTFT_SECONDS),
        ),
        with_distributions(
            distribution(
                "Output interval buckets",
                "Nearly every interval sits in the 50ms bucket, which shows as one band.",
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
        bucket_snapshot(
            "TTFT bucket counts (last 1m)",
            "One bar per upper bound; `_bucket` is cumulative, so bars form a CDF.",
            splash.bucket_counts(splash.HTTP_TTFT_SECONDS),
        ),
        bucket_snapshot(
            "Request duration bucket counts (last 1m)",
            "One bar per upper bound; the last bar is the total request count.",
            splash.bucket_counts(splash.HTTP_REQUEST_SECONDS),
        ),
    ]


def panel_rows() -> list[tuple[str, list]]:
    return [
        ("Capacity signals", capacity_signals()),
        ("Token & cache flow", token_flow_charts()),
        ("KV, memory & admission", kv_and_admission_charts()),
        ("Request traffic", request_traffic_charts()),
        ("Histogram distributions", histogram_panels()),
    ]


def build_dashboard() -> dashboard.Dashboard:
    builder = (
        dashboard.Dashboard("Splash LLM inference server (SDK)")
        .uid("splash-llm-inference-sdk")
        .tags(["splash", "llm-inference", "generated"])
        .refresh("1m")
        .time("now-1h", "now")
        .timezone("browser")
        .tooltip(dashboard_model.DashboardCursorSync.CROSSHAIR)
    )

    next_id = FIRST_PANEL_ID
    for row_title, panels in panel_rows():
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
