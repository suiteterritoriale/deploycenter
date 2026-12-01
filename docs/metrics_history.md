# Metrics history

`Metric` only holds the current value of each metric. `MetricHistory` keeps one
value per day of the organization-level metrics, to bill usage and chart it over
time. It cannot be backfilled: history starts the day the task first runs.

## Where the values come from

The history copies `Metric`, so it is only as good as the scrapes that fill it:

- `scrape_all_service_metrics` (02:00) reads each service's `metrics_endpoint`
  in bulk. Messages returns `storage_used` per SIRET there (`maildomain_users`),
  deduplicated per domain, which is the figure to bill on.
- `scrape_all_organization_usage_metrics` (03:00) is for the services with no
  bulk endpoint (drive). With `"usage_metrics_org_scrape": true` in its config,
  the service's `usage_metrics_endpoint` is requested once per organization with
  an active subscription (`account_type=organization`, `account_id_key=siret`),
  one second apart. A failing organization is skipped and keeps its stored
  value. Drive should get a bulk endpoint to replace this loop.

Values stored by on-demand `POST /entitlements` calls are fresher than the
scrape, but they only exist for the organizations that were queried.

## Recording

The `record_metric_history` task runs every day at 05:00 (`cron.json`), after
the scrapes. It reads `Metric`, it does not call the services.

A service opts in with the metric keys to keep in its config:

```json
{"history_keys": ["storage_used"]}
```

For each active subscription to the service and each key, it records one row
`(date, service, organization, key)` with the value and the operator running the
subscription that day. Rerunning the task on the same day overwrites its rows.

An organization-level value is a `Metric` without an account (the service's
`metrics_endpoint`) or on an account of type `organization` (its
`usage_metrics_endpoint`). The first one wins when both exist. Account-level
metrics are not recorded.

## Carried values

Every day of an active subscription has a row, because the usage is billed daily.
When the value was not refreshed that day (failed scrape, organization dropped
from the feed), the last known value is recorded with `is_carried=True`. Days
missed since the last run are filled the same way, up to `MAX_CARRIED_GAP_DAYS`.
Past that, the pair starts over: it has most likely been unsubscribed meanwhile.

## Fee

The price of a GB stored for a month, in euros, is `price_eur_per_gb_month` in
the service config (for example `"0.10"`). An operator's `config_override` can
replace it, for a negotiated price. The monthly price is spread over the year:
a day costs `GB * price * 12 / 365.25`, so a steady usage costs the same every
day.

The fee is computed when the day is recorded and stored on the row (`fee`), so
changing the price only applies from the next recording on. It is empty when no
price is configured. The history keys are expected to be amounts of bytes.

## Units

Storage is in bytes, and a GB is 1000^3 bytes, as in drive and messages.

## API

`GET /api/v1.0/operators/<operator_id>/usage/?granularity=day|month` returns one
result per period, service and key, summed over the organizations the operator
ran a subscription for that day. `start`, `end`, `service` and `key` are
optional. The "Espace convention" page (superusers only for now) reads it.
