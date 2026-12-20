# Metrics scraping

Deploycenter stores the metrics services report about organizations and their
accounts in `Metric`, one current value per (service, organization, account,
key). They are read by the entitlements (quotas), the exports and the
[history](metrics_history.md).

A service gets its metrics in three ways:

- the **bulk scrape** (`scrape_all_service_metrics`, daily) reads
  `metrics_endpoint` or `metrics_csv`, for every organization at once;
- the **usage endpoint** (`usage_metrics_endpoint`) is called for one
  account or one organization: on demand by `POST /api/v1.0/entitlements/`,
  and daily for each subscribed organization when `usage_metrics_org_scrape`
  is set (`scrape_all_organization_usage_metrics`);
- the service **pushes** items in the body of `POST /api/v1.0/entitlements/`
  (`usage_metrics`), in the usage endpoint's item format.

## Service config

All keys live in the service's `config`. An operator's config override is not
read by the scrapes.

| Key | Used by | Meaning |
| --- | --- | --- |
| `metrics_endpoint` | bulk scrape | URL of the bulk JSON endpoint |
| `metrics_csv` | bulk scrape | URL of a CSV file. Takes precedence over `metrics_endpoint` |
| `metrics_csv_mapping` | CSV | `{"<column>": "<field>"}`, see [CSV](#csv). Required |
| `metrics_csv_default_values` | CSV | `{"<field>": value}` for every row, overridden by a non-empty cell |
| `metrics_csv_delimiter` | CSV | Default `,` |
| `metrics_auth_token` | bulk scrape, CSV | Sent as `Authorization: <type> <token>` |
| `metrics_auth_token_type` | bulk scrape | Default `Bearer`. The CSV always uses `Bearer` |
| `metrics_endpoint_headers` | bulk scrape, CSV | Extra request headers, `{"name": "value"}` |
| `metrics_limit` | bulk scrape | Page size, default 1000 |
| `usage_metrics_endpoint` | usage endpoint | URL of the usage endpoint |
| `usage_metrics_auth_token` | usage endpoint | As `metrics_auth_token`. The `metrics_*` credentials are never used for this endpoint |
| `usage_metrics_auth_token_type` | usage endpoint | Default `Bearer` |
| `usage_metrics_endpoint_headers` | usage endpoint | Extra request headers |
| `usage_metrics_limit` | usage endpoint | Page size, default 1000 |
| `usage_metrics_org_scrape` | daily scrape | `true` to request the usage endpoint once per subscribed organization |
| `trusted_account_binding` | all | Lets the service bind an account id to an account found by email, see [accounts](accounts.md#trusted-service-flag) |
| `history_keys`, `price_eur_per_gb_month` | history | See [metrics history](metrics_history.md) |

Example, for a service with both endpoints:

```json
{
  "metrics_endpoint": "https://service.example/external_api/v1.0/metrics/",
  "metrics_auth_token": "...",
  "usage_metrics_endpoint": "https://service.example/external_api/v1.0/metrics/usage/",
  "usage_metrics_auth_token": "...",
  "usage_metrics_auth_token_type": "Api-Key"
}
```

## Endpoint contract

Both endpoints follow the same contract.

### Request

A `GET`, with the auth header and extra headers above, and `limit` and
`offset` added to the query string after any filters. The request times out
after 30 seconds. The daily scrapes retry connection errors, timeouts, 429 and
5xx responses (see [metrics history](metrics_history.md)); on-demand calls do
not.

### Response

Either a JSON list of items, or a page:

```json
{"count": 2, "results": [{...}, {...}]}
```

Deploycenter requests the next page (`offset += limit`, one second later) until
a page is empty or `offset + len(results) >= count`. The service must honour
`limit` and `offset`: one that pages differently (for example DRF's `page`
and `page_size`) gets the same page requested again, and its other items are
never read.

Any failure (HTTP error, invalid JSON, unexpected shape) fails the whole fetch.

### Items

```json
{
  "siret": "21750001600019",
  "account": {"type": "user", "id": "oidc-sub", "email": "alice@example.fr"},
  "metrics": {"storage_used": 1234}
}
```

- **Organization**: `siret`, `siren`, `insee` (as strings), or `autodetect_id`,
  which is read as a SIRET, SIREN or INSEE code from its length (14, 9 or 5
  digits). Spaces are removed. The SIRET is matched first, then the SIREN, then
  the INSEE code. A SIREN or INSEE code shared by several organizations gives
  the value to only one of them. An item matching no organization is logged
  (`Organization not found for identifiers`) and skipped.
- **Account** (optional): `type`, `id` and `email`, as strings. Without
  `account`, or without an `id`, the metrics are about the organization itself.
  An `organization` account without an `id` gets the organization's SIRET. See
  [accounts](accounts.md) for how accounts are matched and created.
- **Metrics**: a map of key to number. `null` values are skipped. `Metric.value`
  holds 14 digits before the decimal point and 6 after.

An item without metrics, or with an account that cannot be saved, is logged and
skipped. A value that does not fit `Metric.value` fails the whole store, except
in the daily organization scrape, which checks each answer first.

### Stale rows

After a complete bulk scrape, the organization-level rows (no account) of the
service that it did not refresh are deleted: the organization left the feed or
the key was dropped. Rows with an account are never deleted this way, so
neither are the usage endpoint's `organization` account rows. A failed fetch
deletes nothing.

## Usage endpoint

Deploycenter sends these filters:

| Call | Query |
| --- | --- |
| Account, on demand | `account_type=<type>`, plus `account_id_value=<id>` and/or `account_email=<email>` as received |
| Organization, on demand | `account_type=organization&account_id_key=siret&account_id_value=<siret>` |
| Organization, daily | same as above, for each SIRET with an active subscription |

On demand, the organization is only requested when one of the service's
entitlements has an organization level. A request is skipped for an account
type the caller already pushed in `usage_metrics`. Pushed items about another
organization than the queried SIRET are dropped. An on-demand failure is logged
and the entitlements are still answered from the stored values.

For the daily organization scrape, an answer is only stored when every item is
about the requested SIRET and has a storable account and values. The
organizations are requested one second apart, so the job takes about one second
per subscribed organization. Failures are described in
[metrics history](metrics_history.md).

### Drive

Drive serves `GET /external_api/v1.0/metrics/usage/` when it runs with
`METRICS_ENABLED`, behind its API key.

- `account_type=organization` needs `account_id_key` and `account_id_value`.
  The key is any OIDC claim: Drive adds up the `storage_used` (bytes) of the
  files created by its active users whose claim has that value. It always
  answers one item, with `0` for an organization without users. Users whose
  login sent no `siret` claim are in no organization.
- `account_type=user` lists users with their own `storage_used`, filtered by
  `account_email`, or by `account_id_key=sub|email` with `account_id_value`.
  The claims in Drive's `METRICS_USER_CLAIMS_EXPOSED` are added to each item.
  It pages with `page` and `page_size`, so it cannot be used as a bulk
  `metrics_endpoint`.
- `limit` and `offset` are ignored, which is harmless for a single item.
- Drive also pushes the user's and its organization's items on every
  entitlements call.

Drive therefore needs `usage_metrics_org_scrape` for a daily value per
organization.

## CSV

`metrics_csv` is fetched with `metrics_auth_token` (always `Bearer`) and
`metrics_endpoint_headers`, then read with `csv.DictReader` and
`metrics_csv_delimiter`. Each row becomes an item through
`metrics_csv_mapping`, from column name to field: an organization identifier
(`siret`, `siren`, `insee` or `autodetect_id`) or `metrics.<key>`. Empty cells
are ignored. A row without an identifier or without metrics is skipped.

```json
{
  "metrics_csv": "https://stats.example/export.csv",
  "metrics_csv_delimiter": ";",
  "metrics_csv_mapping": {"SIRET": "siret", "Utilisateurs": "metrics.tu"},
  "metrics_csv_default_values": {"metrics.active": 1}
}
```
