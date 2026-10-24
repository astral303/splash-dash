"""PromQL for the Splash LLM inference server's `splash_*` metrics.

Every expression here is deliberately built through a named helper so the
dashboard code reads as intent ("submitted requests per minute") rather than
as repeated PromQL strings.
"""

# Fixed window used for counter and histogram rates.
ONE_MINUTE = "[1m]"

# Ratios of sparse events need a window wide enough to hold both outcomes:
# a minute of idle decoding has no cache lookups at all.
LOOKUP_WINDOW_LABEL = "1h"
LOOKUP_WINDOW = f"[{LOOKUP_WINDOW_LABEL}]"

# Short window: bursty generation averages away inside a minute.
BURST_INTERVAL_SECONDS = 20
BURST_WINDOW = f"[{BURST_INTERVAL_SECONDS}s]"

# Exponential moving average weight for the smoothed throughput series.
SMOOTHING_ALPHA = 0.2

# A single big reading answers "how have I been doing lately", so it is
# amortized over a window that spans many requests rather than one burst.
AMORTIZED_WINDOW_LABEL = "30m"
AMORTIZED_WINDOW = f"[{AMORTIZED_WINDOW_LABEL}]"

# Drafts arrive in bursts, so the acceptance ratio needs a shorter window.
ACCEPTANCE_WINDOW_SECONDS = 10
ACCEPTANCE_WINDOW = f"[{ACCEPTANCE_WINDOW_SECONDS}s]"

# --- Counters (always end in `_total`) -----------------------------------------
REQUESTS_SUBMITTED_TOTAL = "splash_requests_submitted_total"
REQUESTS_COMPLETED_TOTAL = "splash_requests_completed_total"
REQUESTS_FAILED_TOTAL = "splash_requests_failed_total"
REQUESTS_CANCELLED_TOTAL = "splash_requests_cancelled_total"

DECODE_OUTPUT_TOKENS_TOTAL = "splash_decode_output_tokens_total"
DECODE_WALL_MILLISECONDS_TOTAL = "splash_decode_wall_milliseconds_total"
PREFILL_INPUT_TOKENS_TOTAL = "splash_prefill_input_tokens_total"
PREFILL_WALL_MILLISECONDS_TOTAL = "splash_prefill_wall_milliseconds_total"

CACHE_HITS_TOTAL = "splash_cache_hits_total"
CACHE_COLD_MISSES_TOTAL = "splash_cache_cold_misses_total"
CACHE_REUSED_TOKENS_TOTAL = "splash_cache_reused_tokens_total"
CACHE_DEDUPLICATED_KV_TOKENS_TOTAL = "splash_cache_deduplicated_kv_tokens_total"

DRAFTED_TOKENS_TOTAL = "splash_drafted_tokens_total"
ACCEPTED_DRAFT_TOKENS_TOTAL = "splash_accepted_draft_tokens_total"
DRAFT_CONTEXT_ROWS_TOTAL = "splash_draft_context_materialization_rows_total"

KV_PAGES_MOVED_TOTAL = "splash_kv_pages_moved_total"
KV_EXTENT_ALLOCATIONS_TOTAL = "splash_kv_extent_allocations_total"
KV_EXTENT_COMPACTIONS_TOTAL = "splash_kv_extent_compactions_total"
KV_EXTENT_RELEASES_TOTAL = "splash_kv_extent_releases_total"

STATE_PUBLICATIONS_TOTAL = "splash_state_publications_total"
STATE_EVICTIONS_TOTAL = "splash_state_evictions_total"
STATE_IN_USE_EVICTIONS_TOTAL = "splash_state_in_use_evictions_total"

MEMORY_DENIED_RESERVATIONS_TOTAL = "splash_memory_denied_reservations_total"
CAPACITY_FAILURES_TOTAL = "splash_capacity_failures_total"

SCHEDULER_DECODE_BATCHES_TOTAL = "splash_scheduler_decode_batches_total"
SCHEDULER_PREFILL_BATCHES_TOTAL = "splash_scheduler_prefill_batches_total"

# --- Gauges (instantaneous values: counts, bytes, already-computed percentiles)
PREFILL_TOKENS_PER_SECOND = "splash_prefill_tokens_per_second"
DECODE_TOKENS_PER_SECOND = "splash_decode_tokens_per_second"
TTFT_P95_MILLISECONDS = "splash_ttft_p95_milliseconds"
ITL_P95_MILLISECONDS = "splash_itl_p95_milliseconds"
DRAFT_ACCEPTANCE_RATIO = "splash_draft_acceptance_ratio"
KV_EXTENT_COMPACT_MAX_MILLISECONDS = "splash_kv_extent_compact_max_milliseconds"

SCHEDULER_QUEUED = "splash_scheduler_queued"
SCHEDULER_PREFILLING = "splash_scheduler_prefilling"
SCHEDULER_DECODING = "splash_scheduler_decoding"
FRONTEND_ACTIVE = "splash_frontend_active"
FRONTEND_WAITING = "splash_frontend_waiting"
ADMISSION_WAITING_CONCURRENCY = "splash_admission_waiting_concurrency"
ADMISSION_WAITING_MEMORY = "splash_admission_waiting_memory"
ADMISSION_HELD_BEHIND_REFUSAL = "splash_admission_held_behind_refusal"
ADMISSION_RESTORING = "splash_admission_restoring"

MEMORY_CURRENT_BYTES = "splash_memory_current_bytes"
MEMORY_LIMIT_BYTES = "splash_memory_limit_bytes"
MEMORY_HEADROOM_BYTES = "splash_memory_headroom_bytes"
MEMORY_PEAK_BYTES = "splash_memory_peak_bytes"
MEMORY_PRESSURE = "splash_memory_pressure"
KV_ALLOCATED_BYTES = "splash_kv_allocated_bytes"
KV_RECLAIMABLE_BYTES = "splash_kv_reclaimable_bytes"
DISK_USED_BYTES = "splash_disk_used_bytes"
DISK_LIMIT_BYTES = "splash_disk_limit_bytes"
DISK_WRITES_GATED = "splash_disk_writes_gated"

KV_PAGES_ALLOCATED = "splash_kv_pages_allocated"
KV_PAGES_CACHE = "splash_kv_pages_cache"
KV_FREE_ALLOCATED_PAGES = "splash_kv_free_allocated_pages"

READY = "splash_ready"
METAL_HEALTHY = "splash_metal_healthy"
THERMAL_STATE = "splash_thermal_state"

# --- Histograms (named after their unit, so `<name>_bucket|_count|_sum`) ------
HTTP_REQUEST_SECONDS = "splash_http_request_seconds"
HTTP_TTFT_SECONDS = "splash_http_ttft_seconds"
OUTPUT_INTERVAL_SECONDS = "splash_output_interval_seconds"
PREPARATION_SECONDS = "splash_preparation_seconds"
TOKENIZATION_SECONDS = "splash_tokenization_seconds"
TEMPLATE_SECONDS = "splash_template_seconds"
GRAMMAR_SECONDS = "splash_grammar_seconds"

# Related histograms read as one distribution.
PRE_PROCESSING_STAGES = "splash_(preparation|tokenization|template|grammar)_seconds"


def counter_rate(counter_total: str, window: str = ONE_MINUTE) -> str:
    """Requests, tokens and rows are monotonic counters: always read as a rate.
    The window is a parameter because a burst chart wants 20s buckets while
    sparse event counters need a minute or more to hold anything at all."""
    return f"sum(rate({counter_total}{window}))"


def counter_increase(counter_total: str) -> str:
    """`increase()` counts what actually happened per sample, so a counter reset
    cannot inflate a sparse event count the way `rate()` extrapolates it."""
    return f"sum(increase({counter_total}{ONE_MINUTE}))"


def gauge(metric: str) -> str:
    """Gauges are sampled values, so average across the instance's label sets."""
    return f"avg({metric})"


def total_of(*metrics: str) -> str:
    return " + ".join(gauge(metric) for metric in metrics)


def ratio(numerator_total: str, denominator_total: str) -> str:
    guarded_denominator = f"clamp_min({counter_rate(denominator_total)}, 1)"
    return f"{counter_rate(numerator_total)} / {guarded_denominator}"


def bucket_counts(histogram_seconds: str) -> str:
    """Cumulative bucket rates; the `le` labels become the heatmap's y axis."""
    return f"sum by (le) (rate({histogram_seconds}_bucket{ONE_MINUTE}))"


def quantile(fraction: float, histogram_seconds: str) -> str:
    return f"histogram_quantile({fraction}, {bucket_counts(histogram_seconds)})"


def summed_bucket_counts(histogram_regex: str) -> str:
    """Sum related histograms into one distribution view via the `__name__` regex."""
    return f'sum by (le) (rate({{__name__=~"{histogram_regex}_bucket"}}{ONE_MINUTE}))'


def pre_processing_bucket_counts() -> str:
    """Preparation, tokenization, template and grammar summed into one distribution."""
    return summed_bucket_counts(PRE_PROCESSING_STAGES)


def average_seconds(histogram_seconds: str) -> str:
    return (
        f"rate({histogram_seconds}_sum{ONE_MINUTE})"
        f" / clamp_min(rate({histogram_seconds}_count{ONE_MINUTE}), 1)"
    )


def milliseconds(seconds_expression: str) -> str:
    """Latency histograms are in seconds; panels display them in milliseconds."""
    return f"{seconds_expression} * 1000"


def average_tokens_per_wall_second(tokens_total: str, wall_milliseconds_total: str) -> str:
    """Throughput per wall-clock second the stage actually spent, not per elapsed minute.

    Generation is bursty, so a bare counter rate is smoothed by idle time, while the
    `*_tokens_per_second` gauges are process averages that barely move on a long-running
    server. The `> 0` guard on the wall clock drops windows where the stage did no work.
    """
    return (
        f"1000 * ("
        f"rate({tokens_total}{BURST_WINDOW})"
        f" / (rate({wall_milliseconds_total}{BURST_WINDOW}) > 0)"
        ")"
    )


def smoothed(expression: str, alpha: float = SMOOTHING_ALPHA) -> str:
    """Exponential moving average, so step-to-step burst jitter stops hiding the trend.

    `smooth_exponential` is a VictoriaMetrics MetricsQL extension: vanilla
    Prometheus has no such function, so these series only evaluate against the VM
    datasource.
    """
    return f"smooth_exponential({expression}, {alpha})"


def carried(expression: str) -> str:
    """MetricsQL's gap filler: an empty window keeps the previous value instead
    of breaking the line."""
    return f"keep_last_value({expression})"


def smoothed_throughput(tokens_total: str, wall_milliseconds_total: str) -> str:
    """Throughput trend: smoothed, and the work-free windows that the `> 0`
    guard drops are carried over rather than left as gaps in the line."""
    return carried(smoothed(average_tokens_per_wall_second(tokens_total, wall_milliseconds_total)))


def milliseconds_per_output_token() -> str:
    """Decode wall time divided by tokens emitted: the cost of one forward step."""
    return (
        f"rate({DECODE_WALL_MILLISECONDS_TOTAL}{ONE_MINUTE})"
        f" / clamp_min(rate({DECODE_OUTPUT_TOKENS_TOTAL}{ONE_MINUTE}), 1)"
    )


def cache_hit_ratio() -> str:
    """Cache hits over lookups, wide enough that lookups are present at all.

    The engine counts one lookup per prompt (Engine.cpp), so these counters
    move a few times an hour: over a short window this is meaningless and
    reads as 100%, because decoding work changes neither counter (0/0, dropped
    as no data) and the next window holding a hit but not its cold miss is
    1/0 -> 1. A hit ratio is a ratio over many requests, hence `LOOKUP_WINDOW`.
    """
    hits = f"sum(rate({CACHE_HITS_TOTAL}{LOOKUP_WINDOW}))"
    misses = f"sum(rate({CACHE_COLD_MISSES_TOTAL}{LOOKUP_WINDOW}))"
    return f"{hits} / ({hits} + {misses})"


def prefix_reuse_share() -> str:
    """Token-level reuse instead of recompute: the engine accumulates the
    reused prompt prefix (`cache_reused_tokens_total`) separately from the
    tokens it actually prefilled (`prefill_input_tokens_total`), so the two
    counts add up to the prompt and their ratio is the share never recomputed.
    Unlike the request-level hit ratio this sees a partial refill: a prefix
    divergence drops the share well below 100% instead of registering only as
    one cold miss in a hundred hits."""
    reused = f"sum(increase({CACHE_REUSED_TOKENS_TOTAL}{AMORTIZED_WINDOW}))"
    computed = f"sum(increase({PREFILL_INPUT_TOKENS_TOTAL}{AMORTIZED_WINDOW}))"
    return f"{reused} / ({reused} + {computed})"


def draft_acceptance_ratio() -> str:
    return ratio(ACCEPTED_DRAFT_TOKENS_TOTAL, DRAFTED_TOKENS_TOTAL)


def _acceptance_ratio(aggregator: str, window: str = ACCEPTANCE_WINDOW) -> str:
    """Accepted draft tokens over drafted tokens inside one window. The `> 0`
    guard drops windows where nothing was drafted."""
    return (
        f"{aggregator}({ACCEPTED_DRAFT_TOKENS_TOTAL}{window})"
        f" / ({aggregator}({DRAFTED_TOKENS_TOTAL}{window}) > 0)"
    )


def acceptance_rate() -> str:
    """Draft acceptance over one 10s window. `increase()` counts the real
    per-sample increments, so a counter reset cannot inflate the ratio."""
    return _acceptance_ratio("increase")


def amortized_acceptance_rate() -> str:
    """Acceptance amortized over 30m: a big single reading should answer
    "how have I been doing lately", which a 10s window cannot."""
    return _acceptance_ratio("increase", AMORTIZED_WINDOW)


def smoothed_acceptance_rate() -> str:
    """Acceptance trend: `rate()` extrapolates across the sampling step so the
    moving average has something to smooth, and empty draft windows carry the
    last value rather than dropping out."""
    return carried(smoothed(_acceptance_ratio("rate")))


def queue_depth() -> str:
    """Requests parked anywhere in the admission or scheduling pipeline."""
    return total_of(
        SCHEDULER_QUEUED,
        FRONTEND_WAITING,
        ADMISSION_WAITING_CONCURRENCY,
        ADMISSION_WAITING_MEMORY,
        ADMISSION_HELD_BEHIND_REFUSAL,
    )


def thermal_state(state: str) -> str:
    """`splash_thermal_state` reports which tier it is in through a label value;
    exactly one of these selects 1."""
    return f'{THERMAL_STATE}{{state="{state}"}}'


def thermal_state_level() -> str:
    """Collapses the thermal label switch to one number: 0 nominal, 1 fair,
    2 serious, 3 critical; nominal contributes nothing."""
    return (
        f"3 * avg({thermal_state('critical')})"
        f" + 2 * avg({thermal_state('serious')})"
        f" + avg({thermal_state('fair')})"
    )


def disk_writes_gated(state: str) -> str:
    """`splash_disk_writes_gated` reports whether disk writes are being throttled
    through a label value; exactly one of these selects 1."""
    return f'{DISK_WRITES_GATED}{{state="{state}"}}'


def disk_writes_gated_level() -> str:
    """Collapses the disk-write gating switch to one number: 0 open, 1 budget
    (throttled to a budget), 2 closed; uncoupled contributes nothing."""
    return f"2 * avg({disk_writes_gated('closed')}) + avg({disk_writes_gated('budget')})"


def memory_utilization() -> str:
    return f"avg({MEMORY_CURRENT_BYTES}) / avg({MEMORY_LIMIT_BYTES})"


def memory_pressure(state: str) -> str:
    """`splash_memory_pressure` states which pressure tier it is in through a
    label value; exactly one of these selects 1."""
    return f'{MEMORY_PRESSURE}{{state="{state}"}}'


def memory_pressure_level() -> str:
    """Collapses the pressure label switch to one number: 0 normal, 1 warning,
    2 critical. Normal is left implicit because it contributes nothing."""
    return f"2 * avg({memory_pressure('critical')}) + avg({memory_pressure('warning')})"
