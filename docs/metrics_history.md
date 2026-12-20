# Metrics history

`Metric` only holds the current value of each metric. `MetricHistory` keeps one
value per day of the organization-level metrics, to bill usage and chart it over
time. It cannot be backfilled: history starts the day the task first runs.

## Where the values come from

The history copies `Metric`, so it is only as good as the scrapes that fill it
(see [metrics scraping](metrics.md) for their config and contract):

- `scrape_all_service_metrics` reads each service's `metrics_endpoint`
  in bulk. Messages returns `storage_used` per SIRET there (`maildomain_users`),
  deduplicated per domain, which is the figure to bill on.
- `scrape_all_organization_usage_metrics` is for the services with no
  bulk endpoint (drive). With `"usage_metrics_org_scrape": true` in its config,
  the service's `usage_metrics_endpoint` is requested once per organization with
  an active subscription (`account_type=organization`, `account_id_key=siret`),
  one second apart. An answer is only stored when every item is about the
  requested SIRET and has a storable account and values. A failing
  organization is skipped and keeps its stored value. After `MAX_CONSECUTIVE_FAILURES` failures in a row showing the service
  is unavailable (connection error, timeout, 5xx, 429 or invalid JSON), the
  remaining organizations are skipped too. A 4xx or an invalid item is about one
  organization and does not count. Drive should get a bulk endpoint to replace
  this loop.

Both scrapes retry a request `RETRY_ATTEMPTS` times on a connection error, a
timeout, a 429 or a 5xx, waiting 0, 10 then 20 seconds. `Retry-After` is
ignored so a service cannot hold the job. On-demand fetches are not retried.

Values stored by on-demand `POST /entitlements` calls are fresher than the
scrape, but they only exist for the organizations that were queried.

## Recording

The `record_metric_history` task runs every day at 02:00 (`cron.json`), in the
same job as the two scrapes and right after them. The jobs are chained with `;`,
so a failed scrape does not prevent the history from being recorded. It reads
`Metric`, it does not call the services.

A service opts in with the metric keys to keep in its config:

```json
{"history_keys": ["storage_used"]}
```

For each active subscription to the service and each key, it records one row
`(date, service, organization, key)` with the value and the operator running the
subscription that day. Rerunning the task on the same day overwrites its rows,
except that a value recorded earlier that day is kept when `Metric` no longer
has one. Each service is recorded in its own transaction, holding a lock on the
service row so two runs cannot interleave. A service that fails is logged and
the others are still recorded.

An organization-level value is a `Metric` without an account (the service's
`metrics_endpoint`) or on an account of type `organization` (its
`usage_metrics_endpoint`). The first one wins when both exist. Account-level
metrics are not recorded.

## Carried values

The usage is billed daily, so an active subscription gets a row every day, as
long as there is a value to record: a current `Metric`, or a row recorded in the
last `MAX_CARRIED_GAP_DAYS` days to carry over. When the value was not refreshed
that day (failed scrape, organization dropped from the feed), the last known
value is recorded with `is_carried=True`. Days missed since the last run are
filled the same way. Past that window, the pair starts over: it has most likely
been unsubscribed meanwhile.

A value recorded although it was last measured more than `STALE_ALERT_DAYS`
days before is logged as an error (so in Sentry), once per service and run,
with the SIRETs of the first `STALE_LOGGED_ORGANIZATIONS` organizations. It was
last measured on the day of its `Metric`, or on the last day recorded without
`is_carried`, whichever is later.

The days filled in belong to the operator of the last row recorded, and are
billed at its price. When the subscription was transferred meanwhile, the date
is unknown, so the new operator only gets the days from the run on.

## Fee

The price of a GB stored for a month, in euros, is `price_eur_per_gb_month` in
the service config (for example `"0.10"`). An operator's `config_override` can
replace it, for a negotiated price. The monthly price is spread over the year:
a day costs `GB * price * 12 / 365.25`, so a steady usage costs the same every
day. A month therefore costs in proportion to its days: at steady usage, a
February is about 8% under the monthly price and a 31-day month about 1.8% over.

The fee is computed when the day is recorded and stored on the row (`fee`), so
changing the price only applies from the next recording on. It is empty when no
price is configured. The API returns no fee for a period where any day has none. The history keys are expected to be amounts of bytes.

## Units

Storage is in bytes, and a GB is 1000^3 bytes, as in drive and messages.

## API

`GET /api/v1.0/operators/<operator_id>/usage/?granularity=day|month|year` returns one
result per period, service and key, summed over the organizations the operator
ran a subscription for that day. `start`, `end`, `service` and `key` are
optional. The "Espace convention" page reads it.
