# DORA metrics definitions

from prometheus_client import Counter, Histogram

# DORA Metric 1: Deployment Frequency

DEPLOYMENTS_COUNTER = Counter(
    "dora_deployments_total",
    "Total number of deployments",
    ["service_name", "status"]
)

# DORA Metric 2: Lead Time for Changes
LEAD_TIME_BUCKETS = [300, 900, 3600, 14400, 86400, 259200, 604800]
LEAD_TIME_HISTOGRAM = Histogram(
    "dora_lead_time_for_change_seconds",
    "Distribution of lead time for changes",
    ["service_name", "jira_key"],
    buckets=LEAD_TIME_BUCKETS
)

# Initialize with 0 so it appears in Grafana immediately
DEPLOYMENTS_COUNTER.labels(service_name="unknown", status="none").inc(0)