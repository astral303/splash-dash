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

import promql


OUTPUT_DIR = Path(__file__).with_name("target")
OUTPUT_PATH = OUTPUT_DIR / "splash-llm-inference-dashboard.json"

PROMETHEUS_DATASOURCE = common.DataSourceRef(type_val="prometheus", uid="Prometheus")
QUERY_REFERENCE_IDS = "ABCDE"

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
HEALTH_STEPS = [(None, RED), (2, YELLOW), (3, GREEN)]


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


def chart(title: str, description: str, unit: str) -> timeseries.Panel:
    return (
        timeseries.Panel()
        .title(title)
        .description(description)
        .unit(unit)
        .datasource(PROMETHEUS_DATASOURCE)
        .span(FULL_WIDTH)
        .height(CHART_HEIGHT)
        .min(0)
        .legend(table_legend())
        .draw_style(common.GraphDrawStyle.LINE)
        .line_width(1)
        .fill_opacity(20)
    )


def table_legend() -> panel_options.VizLegendOptions:
    return (
        panel_options.VizLegendOptions()
        .display_mode(common.LegendDisplayMode.TABLE)
        .placement(common.LegendPlacement.BOTTOM)
        .show_legend(True)
    )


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
        signal("Requests submitted", units.RequestsPerSecond, promql.counter_rate(promql.REQUESTS_SUBMITTED_TOTAL)),
        signal("Requests completed", units.RequestsPerSecond, promql.counter_rate(promql.REQUESTS_COMPLETED_TOTAL)),
        instrument("TTFT p95", units.Milliseconds, promql.gauge(promql.TTFT_P95_MILLISECONDS))
        .min(0)
        .max(20_000)
        .thresholds(colored_thresholds(TTFT_STEPS)),
        instrument("ITL p95", units.Milliseconds, promql.gauge(promql.ITL_P95_MILLISECONDS))
        .min(0)
        .max(100)
        .thresholds(colored_thresholds(ITL_STEPS)),
        signal("KV cache hit ratio", units.PercentUnit, promql.cache_hit_ratio()),
        instrument("Draft acceptance ratio", units.PercentUnit, promql.gauge(promql.DRAFT_ACCEPTANCE_RATIO))
        .min(0)
        .max(1)
        .thresholds(colored_thresholds(ACCEPTANCE_STEPS)),
        instrument("Requests waiting", units.Short, promql.queue_depth())
        .min(0)
        .max(20)
        .thresholds(colored_thresholds(QUEUE_STEPS)),
        instrument("Health signals", units.Short, promql.health_signals())
        .min(0)
        .max(3)
        .thresholds(colored_thresholds(HEALTH_STEPS)),
    ]


def request_traffic_charts() -> list:
    return [
        with_series(
            chart(
                "Request traffic",
                "Submitted, completed, failed and cancelled requests per minute.",
                units.RequestsPerSecond,
            ),
            (promql.counter_rate(promql.REQUESTS_SUBMITTED_TOTAL), "submitted"),
            (promql.counter_rate(promql.REQUESTS_COMPLETED_TOTAL), "completed"),
            (promql.counter_rate(promql.REQUESTS_FAILED_TOTAL), "failed"),
            (promql.counter_rate(promql.REQUESTS_CANCELLED_TOTAL), "cancelled"),
        ),
        with_series(
            chart(
                "Request duration",
                "End-to-end HTTP duration from splash_http_request_seconds buckets.",
                units.Seconds,
            ),
            (promql.quantile(0.5, promql.HTTP_REQUEST_SECONDS), "p50"),
            (promql.quantile(0.9, promql.HTTP_REQUEST_SECONDS), "p90"),
            (promql.quantile(0.99, promql.HTTP_REQUEST_SECONDS), "p99"),
            (promql.average_seconds(promql.HTTP_REQUEST_SECONDS), "mean"),
        ),
        with_series(
            chart(
                "Time to first token",
                "TTFT percentiles from the HTTP histogram, with the server's own p95 gauge for comparison.",
                units.Milliseconds,
            ),
            (promql.milliseconds(promql.quantile(0.5, promql.HTTP_TTFT_SECONDS)), "p50"),
            (promql.milliseconds(promql.quantile(0.9, promql.HTTP_TTFT_SECONDS)), "p90"),
            (promql.milliseconds(promql.quantile(0.99, promql.HTTP_TTFT_SECONDS)), "p99"),
            (promql.gauge(promql.TTFT_P95_MILLISECONDS), "p95 (server gauge)"),
        ),
        with_series(
            chart(
                "Output interval",
                "Inter-token latency from splash_output_interval_seconds buckets.",
                units.Milliseconds,
            ),
            (promql.milliseconds(promql.quantile(0.5, promql.OUTPUT_INTERVAL_SECONDS)), "p50"),
            (promql.milliseconds(promql.quantile(0.9, promql.OUTPUT_INTERVAL_SECONDS)), "p90"),
            (promql.milliseconds(promql.quantile(0.99, promql.OUTPUT_INTERVAL_SECONDS)), "p99"),
            (promql.gauge(promql.ITL_P95_MILLISECONDS), "p95 (server gauge)"),
        ),
    ]


def token_flow_charts() -> list:
    return [
        with_series(
            chart(
                "Token throughput",
                "Server-side token rates alongside the underlying token counters.",
                units.RequestsPerSecond,
            ),
            (promql.gauge(promql.PREFILL_TOKENS_PER_SECOND), "prefill"),
            (promql.gauge(promql.DECODE_TOKENS_PER_SECOND), "decode"),
            (promql.counter_rate(promql.PREFILL_INPUT_TOKENS_TOTAL), "prefill input"),
            (promql.counter_rate(promql.DECODE_OUTPUT_TOKENS_TOTAL), "decode output"),
        ),
        with_series(
            chart(
                "KV cache reuse",
                "Tokens served from the KV cache versus the cold work they replaced.",
                units.Short,
            ),
            (promql.counter_rate(promql.CACHE_REUSED_TOKENS_TOTAL), "reused tokens"),
            (promql.counter_rate(promql.CACHE_DEDUPLICATED_KV_TOKENS_TOTAL), "deduplicated kv tokens"),
            (promql.counter_rate(promql.CACHE_COLD_MISSES_TOTAL), "cold misses"),
        ),
        with_series(
            chart(
                "Decode cost per token",
                "Wall-clock milliseconds per emitted token, plus the stage wall clocks.",
                units.Milliseconds,
            ),
            (promql.milliseconds_per_output_token(), "ms per token"),
            (promql.counter_rate(promql.DECODE_WALL_MILLISECONDS_TOTAL), "decode wall"),
            (promql.counter_rate(promql.PREFILL_WALL_MILLISECONDS_TOTAL), "prefill wall"),
        ),
        with_series(
            chart(
                "Speculative decoding",
                "Drafted versus accepted tokens and the draft context rows materialised.",
                units.Short,
            ),
            (promql.counter_rate(promql.DRAFTED_TOKENS_TOTAL), "drafted"),
            (promql.counter_rate(promql.ACCEPTED_DRAFT_TOKENS_TOTAL), "accepted"),
            (promql.counter_rate(promql.DRAFT_CONTEXT_ROWS_TOTAL), "context rows"),
        ),
    ]


def kv_and_admission_charts() -> list:
    return [
        with_series(
            chart(
                "Memory & KV footprint",
                "Process, KV cache and disk footprint of the inference server.",
                units.BytesIEC,
            ),
            (promql.gauge(promql.MEMORY_CURRENT_BYTES), "process"),
            (promql.gauge(promql.MEMORY_PEAK_BYTES), "process peak"),
            (promql.gauge(promql.KV_ALLOCATED_BYTES), "kv allocated"),
            (promql.gauge(promql.DISK_USED_BYTES), "disk used"),
        ),
        with_series(
            chart(
                "KV page & extent churn",
                "Maintenance work on the KV allocator: moves, allocations, compactions, releases.",
                units.Short,
            ),
            (promql.counter_rate(promql.KV_PAGES_MOVED_TOTAL), "pages moved"),
            (promql.counter_rate(promql.KV_EXTENT_ALLOCATIONS_TOTAL), "allocations"),
            (promql.counter_rate(promql.KV_EXTENT_COMPACTIONS_TOTAL), "compactions"),
            (promql.counter_rate(promql.KV_EXTENT_RELEASES_TOTAL), "releases"),
        ),
        with_series(
            chart(
                "State store churn",
                "Published, evicted and live entries in the shared state store.",
                units.Short,
            ),
            (promql.counter_rate(promql.STATE_PUBLICATIONS_TOTAL), "publications"),
            (promql.counter_rate(promql.STATE_EVICTIONS_TOTAL), "evictions"),
            (promql.counter_rate(promql.STATE_IN_USE_EVICTIONS_TOTAL), "in-use evictions"),
        ),
        with_series(
            chart(
                "Admission control & capacity",
                "Requests waiting on admission, plus capacity denials and scheduler batches.",
                units.Short,
            ),
            (promql.queue_depth(), "waiting"),
            (promql.gauge(promql.ADMISSION_RESTORING), "restoring"),
            (promql.counter_rate(promql.CAPACITY_FAILURES_TOTAL), "capacity failures"),
            (promql.counter_rate(promql.MEMORY_DENIED_RESERVATIONS_TOTAL), "denied reservations"),
            (promql.counter_rate(promql.SCHEDULER_DECODE_BATCHES_TOTAL), "decode batches"),
            (promql.counter_rate(promql.SCHEDULER_PREFILL_BATCHES_TOTAL), "prefill batches"),
        ),
    ]


def histogram_panels() -> list:
    return [
        with_distributions(
            distribution(
                "Request duration buckets",
                "Cumulative `le` buckets over time; the y axis reads as a CDF.",
            ),
            promql.bucket_counts(promql.HTTP_REQUEST_SECONDS),
        ),
        with_distributions(
            distribution(
                "Time to first token buckets",
                "TTFT distribution; watch for the hot band migrating to larger buckets.",
            ),
            promql.bucket_counts(promql.HTTP_TTFT_SECONDS),
        ),
        with_distributions(
            distribution(
                "Output interval buckets",
                "Nearly every interval sits in the 50ms bucket, which shows as one band.",
            ),
            promql.bucket_counts(promql.OUTPUT_INTERVAL_SECONDS),
        ),
        with_distributions(
            distribution(
                "Pre-processing buckets",
                "Preparation, tokenization, template and grammar summed into one distribution.",
            ),
            promql.pre_processing_bucket_counts(),
        ),
        bucket_snapshot(
            "TTFT bucket counts (last 1m)",
            "One bar per upper bound; `_bucket` is cumulative, so bars form a CDF.",
            promql.bucket_counts(promql.HTTP_TTFT_SECONDS),
        ),
        bucket_snapshot(
            "Request duration bucket counts (last 1m)",
            "One bar per upper bound; the last bar is the total request count.",
            promql.bucket_counts(promql.HTTP_REQUEST_SECONDS),
        ),
    ]


def panel_rows() -> list[tuple[str, list]]:
    return [
        ("Capacity signals", capacity_signals()),
        ("Request traffic", request_traffic_charts()),
        ("Token & cache flow", token_flow_charts()),
        ("KV, memory & admission", kv_and_admission_charts()),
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
