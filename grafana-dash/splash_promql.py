"""PromQL for the Splash LLM inference server's `splash_*` metrics.

Every expression here is deliberately built through a named helper so the
dashboard code reads as intent ("submitted requests per minute") rather than
as repeated PromQL strings.
"""

# Fixed window used for counter and histogram rates.
ONE_MINUTE = "[1m]"

# Percentiles are computed over samples, and these histograms get one sample
# per request: at a request a minute a 1m window would report the single
# request it happens to contain, so a lone stall lifts every percentile at once.
LATENCY_SAMPLE_WINDOW_LABEL = "10m"
LATENCY_SAMPLE_WINDOW = f"[{LATENCY_SAMPLE_WINDOW_LABEL}]"

# Short window: bursty generation averages away inside a minute.
BURST_INTERVAL_SECONDS = 20
BURST_WINDOW = f"[{BURST_INTERVAL_SECONDS}s]"

# Exponential moving average weight for the smoothed throughput series.
SMOOTHING_ALPHA = 0.2

# The reuse share's own ema weight, heavier than the throughput one: the reading
# has to survive the minutes that admitted no request at all.
REUSE_SMOOTHING_ALPHA = 2.0

# The ema's own sampling window, narrower than the one-minute windows the
# bars are drawn from: one minute per turn is enough for the bars, but the ema
# moves only when it is sampled inside the turn, so it is evaluated over twenty
# seconds and stepped at twenty.
# Twenty rather than ten: measured over 2h as separate dip episodes, 6 at
# 10s against 2 at 20s, 3 at 30s, 2 at 1m. Those dips came from the share's
# old denominator, whose halves tick at admission and at prefill completion.
# The current denominator ticks beside the numerator, so the dip counts need
# re-measuring over post-restart history before this window narrows.
REUSE_EMA_WINDOW_SECONDS = 20
REUSE_EMA_WINDOW = f"[{REUSE_EMA_WINDOW_SECONDS}s]"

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
REQUESTS_PROMPT_TOKENS_TOTAL = "splash_requests_prompt_tokens_total"

DECODE_OUTPUT_TOKENS_TOTAL = "splash_decode_output_tokens_total"
DECODE_WALL_MILLISECONDS_TOTAL = "splash_decode_wall_milliseconds_total"
PREFILL_INPUT_TOKENS_TOTAL = "splash_prefill_input_tokens_total"
PREFILL_WALL_MILLISECONDS_TOTAL = "splash_prefill_wall_milliseconds_total"

CACHE_REUSED_TOKENS_TOTAL = "splash_cache_reused_tokens_total"
CACHE_DEDUPLICATED_KV_TOKENS_TOTAL = "splash_cache_deduplicated_kv_tokens_total"
# Too coarse for a *ratio* -- the engine increments one of the two once per
# admitted request (`Engine.cpp`: `if (resumeBoundary) ++cacheHits ... else
# ++coldMisses`), so one prefix divergence is one miss among a hundred hits --
# but that is exactly what makes them a count of admitted requests, and so the
# denominator that turns a token counter into a per-request mean.
CACHE_HITS_TOTAL = "splash_cache_hits_total"
CACHE_COLD_MISSES_TOTAL = "splash_cache_cold_misses_total"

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

# A scheduler stage's occupancy is an instantaneous gauge, and Grafana cannot
# step finer than 5s: a sample can land in the moment after a stage drained. The
# window equals the step so the windows neither overlap nor leave gaps.
OCCUPANCY_WINDOW_SECONDS = 5
OCCUPANCY_WINDOW = f"[{OCCUPANCY_WINDOW_SECONDS}s]"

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
    """`increase()` counts what actually happened in the window, so a counter
    reset cannot inflate a sparse event count the way `rate()` extrapolates it, and
    one request in a minute reads as 1 rather than a scaled estimate. Windowed at
    a minute, which is what the panels drawing it step at: see `PER_MINUTE_INTERVAL`.
    """
    return f"sum(increase({counter_total}{ONE_MINUTE}))"


def gauge(metric: str) -> str:
    """Gauges are sampled values, so average across the instance's label sets."""
    return f"avg({metric})"


def scheduler_occupancy(gauge_metric: str, window: str = OCCUPANCY_WINDOW) -> str:
    """The widest a scheduler counter gets inside the window. An instantaneous `avg()`
    of the gauge reports zero for a request that decoded a moment earlier, and
    Grafana's 5s step cannot be tightened to the 2s scrape; the maximum keeps
    any occupancy inside the step visible -- a queue that filled and drained
    between scrapes still reads non-zero. Measured over 30m at 5s steps, the
    two agree at every point here: the 2s scrape is dense enough that no
    transition hides between samples, so this is insurance against a gap rather
    than a reading that differs today."""
    return f"max_over_time(avg({gauge_metric}){window})"


def total_of(*metrics: str) -> str:
    return " + ".join(gauge(metric) for metric in metrics)


def bucket_rates(histogram_seconds: str, window: str = ONE_MINUTE) -> str:
    """Cumulative bucket rates, the input to `histogram_quantile`: `rate()`
    extrapolates across the step, which is what keeps a percentile line continuous
    even in a window that holds a single sample."""
    return f"sum by (le) (rate({histogram_seconds}_bucket{window}))"


def bucket_counts(histogram_seconds: str, window: str = ONE_MINUTE) -> str:
    """Whole samples per window, which is what a heatmap cell should hold. `increase()`
    counts what actually happened instead of extrapolating a rate: at a request a
    minute a rate is 0.02-something, and one 10-minute request would then colour the
    same as twenty 50 ms ones -- the difference the heatmap exists to show."""
    return f"sum by (le) (increase({histogram_seconds}_bucket{window}))"


def quantile(fraction: float, histogram_seconds: str, window: str = ONE_MINUTE) -> str:
    return f"histogram_quantile({fraction}, {bucket_rates(histogram_seconds, window)})"


def summed_bucket_counts(histogram_regex: str, window: str = ONE_MINUTE) -> str:
    """Sum related histograms into one distribution view via the `__name__` regex."""
    return f'sum by (le) (increase({{__name__=~"{histogram_regex}_bucket"}}{window}))'


def pre_processing_bucket_counts() -> str:
    """Preparation, tokenization, template and grammar summed into one distribution."""
    return summed_bucket_counts(PRE_PROCESSING_STAGES)


def average_seconds(histogram_seconds: str, window: str = ONE_MINUTE) -> str:
    return (
        f"rate({histogram_seconds}_sum{window})"
        f" / clamp_min(rate({histogram_seconds}_count{window}), 1)"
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


def prefix_reuse_share(window: str = AMORTIZED_WINDOW) -> str:
    """The share of a prompt's tokens that were cached: `cache_reused_tokens_total`
    over `requests_prompt_tokens_total`, summed over the admissions the window
    holds. `requests_prompt_tokens_total` counts an admission's whole prompt and
    `cache_reused_tokens_total` the cached prefix inside it, both at one site in
    `completeAdmission`, so both sides of this ratio move at admission.

    Measured over 4 admissions: 698,784 reused + 3,943 computed = 702,727
    prompt tokens, exact. That equality is what lets the ratio read off the
    prompt counter instead of the sum of its halves.

    Not built from `cache_hits_total`/`cache_cold_misses_total`: one of them
    increments once per prompt, so one prefix divergence is one miss among a
    hundred hits and the ratio barely moves."""
    reused = f"sum(increase({CACHE_REUSED_TOKENS_TOTAL}{window}))"
    prompt = f"sum(increase({REQUESTS_PROMPT_TOKENS_TOTAL}{window}))"
    return f"{reused} / {prompt}"


def reused_tokens_per_request(window: str = ONE_MINUTE) -> str:
    """Mean prefix tokens one request took from the cache, which does not grow
    just because more turns went through. The denominator is the engine's own
    per-request counter: `Engine.cpp` runs `++cacheHits; reusedTokens +=
    resumeBoundary` (or `++coldMisses`) once per admitted request, so
    `hits + cold_misses` is how many requests the numerator is summed over.

    No `clamp_min` on purpose: a minute that admits no request evaluates to
    `0/0` and is left out of the series, so a gap means "nothing was asked" while
    a real `0` means the opposite -- a turn that cached nothing. Measured
    over 2h at a 1m step, 12 of 121 minutes carried requests, reading 182304 and
    187712 tokens per request, and a fractional reading such as 72586.667 says
    several requests shared that minute. One minute is the widest window that
    keeps a divergence's own turn visible: anything wider averages it into the
    turns beside it, which is the thing this chart is for."""
    reused = f"sum(increase({CACHE_REUSED_TOKENS_TOTAL}{window}))"
    admitted = (
        f"sum(increase({CACHE_HITS_TOTAL}{window}))"
        f" + sum(increase({CACHE_COLD_MISSES_TOTAL}{window}))"
    )
    return f"{reused} / ({admitted})"


def smoothed_reuse_share(window: str = REUSE_EMA_WINDOW) -> str:
    """The per-admission prefix share, smoothed into a line that moves at the
    turn rather than at the minute: 225 ema points over 2h against 75 at a
    one-minute window, so a divergence starts where it happened instead of at
    the minute that contains it.

    The dip counts that chose the 20s window (6 at 10s, 2 at 20s, 3 at 30s,
    2 at 1m over 2h) were measured against the share's old denominator, whose
    two halves tick apart. They do not carry over to the current denominator;
    this window needs its own measurement before it narrows."""
    return carried(smoothed(prefix_reuse_share(window), REUSE_SMOOTHING_ALPHA))


def _acceptance_ratio(aggregator: str, window: str = ACCEPTANCE_WINDOW) -> str:
    """Accepted draft tokens over drafted tokens inside one window. The `> 0`
    guard drops windows where nothing was drafted."""
    return (
        f"{aggregator}({ACCEPTED_DRAFT_TOKENS_TOTAL}{window})"
        f" / ({aggregator}({DRAFTED_TOKENS_TOTAL}{window}) > 0)"
    )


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


def memory_pressure(state: str) -> str:
    """`splash_memory_pressure` states which pressure tier it is in through a
    label value; exactly one of these selects 1."""
    return f'{MEMORY_PRESSURE}{{state="{state}"}}'


def memory_pressure_level() -> str:
    """Collapses the pressure label switch to one number: 0 normal, 1 warning,
    2 critical. Normal is left implicit because it contributes nothing."""
    return f"2 * avg({memory_pressure('critical')}) + avg({memory_pressure('warning')})"
