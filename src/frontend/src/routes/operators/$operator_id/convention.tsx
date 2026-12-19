import { createFileRoute } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Icon, Spinner } from "@gouvfr-lasuite/ui-components";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Container } from "@/features/layouts/components/container/Container";
import { Breadcrumbs } from "@/features/ui/components/breadcrumbs/Breadcrumbs";
import {
  OperatorsUsageRetrieveGranularity as UsageGranularity,
  UsagePoint,
  useOperatorsServicesRetrieve,
  useOperatorsUsageRetrieve,
} from "@/features/api/gen";

type Unit = "gb" | "eur";

// The usage is billed on the storage, and a GB is decimal, as in drive and
// messages.
const STORAGE_KEY = "storage_used";
const BYTES_PER_GB = 1000 ** 3;

const CHART_HEIGHT = 360;
const CHART_COLOR = "#000091";

const GRANULARITIES: UsageGranularity[] = ["day", "month", "year"];
const UNITS: Unit[] = ["gb", "eur"];

const PERIOD_FORMATS: Record<UsageGranularity, Intl.DateTimeFormatOptions> = {
  day: { day: "2-digit", month: "2-digit", timeZone: "UTC" },
  month: { month: "2-digit", year: "numeric", timeZone: "UTC" },
  year: { year: "numeric", timeZone: "UTC" },
};

type Point = {
  period: string;
  gb: number;
  // Null when any of the services has no fee for the period.
  fee: number | null;
  days: number;
};

/**
 * The points of the selected service (all of them when none is), summed per
 * period and sorted by date.
 *
 * Only the storage is shown: it is what the fee is computed on.
 */
const sumByPeriod = (points: UsagePoint[], serviceId: string): Point[] => {
  const byPeriod = new Map<string, Point>();
  const unpriced = new Set<string>();
  for (const point of points) {
    if (point.key !== STORAGE_KEY) continue;
    if (serviceId && String(point.service) !== serviceId) continue;
    const entry = byPeriod.get(point.period) ?? {
      period: point.period,
      gb: 0,
      fee: null,
      days: 0,
    };
    entry.gb += parseFloat(point.value) / BYTES_PER_GB;
    if (point.fee === null) {
      unpriced.add(point.period);
    } else {
      entry.fee = (entry.fee ?? 0) + parseFloat(point.fee);
    }
    entry.days = Math.max(entry.days, point.days);
    byPeriod.set(point.period, entry);
  }
  // A total missing the fee of one service would pass for the whole bill.
  for (const period of unpriced) {
    const entry = byPeriod.get(period);
    if (entry) entry.fee = null;
  }
  return [...byPeriod.values()].sort((a, b) => a.period.localeCompare(b.period));
};

const ConventionPage = () => {
  const { operator_id: operatorId } = Route.useParams();
  const { t, i18n } = useTranslation();

  const [serviceId, setServiceId] = useState("");
  const [granularity, setGranularity] = useState<UsageGranularity>("day");
  const [unit, setUnit] = useState<Unit>("gb");

  // Every granularity is loaded: the chart shows one, and the tiles read the
  // latest day and the current month.
  const dailyQuery = useOperatorsUsageRetrieve(operatorId, { granularity: "day" });
  const monthlyQuery = useOperatorsUsageRetrieve(operatorId, {
    granularity: "month",
  });
  const yearlyQuery = useOperatorsUsageRetrieve(operatorId, {
    granularity: "year",
  });
  const services = useOperatorsServicesRetrieve(operatorId).data?.data;

  // The selected service is kept as a string, the value of its tab.
  const serviceName = (id: string) =>
    services?.results.find((service) => String(service.id) === id)?.name ??
    `#${id}`;

  const serviceIds = useMemo(() => {
    const ids = new Set<string>();
    for (const query of [dailyQuery, monthlyQuery, yearlyQuery]) {
      for (const point of query.data?.data.results ?? []) {
        if (point.key === STORAGE_KEY) ids.add(String(point.service));
      }
    }
    return [...ids].sort((a, b) => Number(a) - Number(b));
  }, [dailyQuery, monthlyQuery, yearlyQuery]);

  // The selected service can disappear from the tabs (data reloaded, operator
  // changed): fall back to all of them instead of charting nothing.
  const selectedServiceId = serviceIds.includes(serviceId) ? serviceId : "";

  const daily = useMemo(
    () => sumByPeriod(dailyQuery.data?.data.results ?? [], selectedServiceId),
    [dailyQuery.data, selectedServiceId]
  );
  const monthly = useMemo(
    () => sumByPeriod(monthlyQuery.data?.data.results ?? [], selectedServiceId),
    [monthlyQuery.data, selectedServiceId]
  );
  const yearly = useMemo(
    () => sumByPeriod(yearlyQuery.data?.data.results ?? [], selectedServiceId),
    [yearlyQuery.data, selectedServiceId]
  );

  const language = i18n.language;
  const formatGb = (value: number, digits = 2) =>
    `${new Intl.NumberFormat(language, { maximumFractionDigits: digits }).format(
      value
    )} ${t("convention.unit.gb")}`;
  const formatEur = (value: number, digits = 2) =>
    new Intl.NumberFormat(language, {
      style: "currency",
      currency: "EUR",
      minimumFractionDigits: 2,
      maximumFractionDigits: digits,
    }).format(value);

  // The dates are calendar days, not instants: reading and printing them in UTC
  // keeps the day the server gave.
  const formatPeriod = (period: string) =>
    new Intl.DateTimeFormat(language, PERIOD_FORMATS[granularity]).format(
      new Date(period)
    );

  const currentStorage = daily.length > 0 ? daily[daily.length - 1] : null;
  // The server's days are UTC too.
  const now = new Date();
  const monthStart = (monthsBack: number) =>
    new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - monthsBack, 1))
      .toISOString()
      .slice(0, 10);
  const monthFee = (period: string) =>
    monthly.find((point) => point.period === period)?.fee ?? null;
  const currentFee = monthFee(monthStart(0));
  const previousFee = monthFee(monthStart(1));

  const { series, query } = {
    day: { series: daily, query: dailyQuery },
    month: { series: monthly, query: monthlyQuery },
    year: { series: yearly, query: yearlyQuery },
  }[granularity];
  const hasFee = series.some((point) => point.fee !== null);

  const chartData = series.map((point) => ({
    ...point,
    label: formatPeriod(point.period),
    // A period with no fee is a gap, not a zero.
    value: unit === "gb" ? point.gb : point.fee,
  }));

  // A day's fee is a fraction of a cent per GB, so it needs more digits.
  const feeDigits = granularity === "day" ? 4 : 2;
  const formatValue = (value: number) =>
    unit === "gb" ? formatGb(value) : formatEur(value, feeDigits);
  const tickFormatter = (value: number) =>
    new Intl.NumberFormat(language, {
      notation: "compact",
      maximumFractionDigits: unit === "eur" && granularity === "day" ? 3 : 1,
    }).format(value);

  const renderChart = () => {
    if (query.isError) {
      return t("convention.chart.error");
    }
    if (query.isLoading) {
      return <Spinner />;
    }
    if (chartData.length === 0) {
      return t("convention.chart.no_data");
    }
    if (unit === "eur" && !hasFee) {
      return t("convention.chart.no_fee");
    }

    const axes = (
      <>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="label" />
        <YAxis
          tickFormatter={tickFormatter}
          label={{
            value:
              unit === "gb"
                ? t("convention.chart.storage")
                : t("convention.chart.fee"),
            angle: -90,
            position: "insideLeft",
          }}
        />
        <Tooltip
          formatter={(value) => [
            formatValue(Number(value)),
            unit === "gb"
              ? t("convention.chart.storage")
              : t("convention.chart.fee"),
          ]}
          labelFormatter={(label, payload) => {
            const days = (payload[0]?.payload as Point | undefined)?.days;
            // The x axis is the "label" key of chartData: always a string.
            return days === undefined || typeof label !== "string"
              ? label
              : `${label} (${t("convention.chart.days", { count: days })})`;
          }}
        />
      </>
    );

    return (
      <ResponsiveContainer width="100%" height={CHART_HEIGHT}>
        {granularity === "day" ? (
          <AreaChart
            data={chartData}
            margin={{ top: 8, right: 16, left: 8, bottom: 8 }}
          >
            {axes}
            <Area
              type="monotone"
              dataKey="value"
              stroke={CHART_COLOR}
              fill={CHART_COLOR}
              fillOpacity={0.15}
            />
          </AreaChart>
        ) : (
          <BarChart
            data={chartData}
            margin={{ top: 8, right: 16, left: 8, bottom: 8 }}
          >
            {axes}
            <Bar dataKey="value" fill={CHART_COLOR} radius={[4, 4, 0, 0]} />
          </BarChart>
        )}
      </ResponsiveContainer>
    );
  };

  const tabs = [
    { id: "", label: t("convention.tabs.all") },
    ...serviceIds.map((id) => ({ id, label: serviceName(id) })),
  ];

  return (
    <Container
      titleNode={
        <>
          {/* Like the metrics, this is a top level page, so it is its own root. */}
          <Breadcrumbs
            items={[
              {
                content: (
                  <span className="c__breadcrumbs__button">
                    <Icon name="receipt_long" />
                    {t("convention.title")}
                  </span>
                ),
              },
            ]}
          />
          <div className="dc__container__content__subtitle">
            {t("convention.subtitle")}
          </div>
        </>
      }
    >
      <div className="dc__convention__tiles">
        <div className="dc__convention__tile">
          <div className="dc__convention__tile__label">
            {t("convention.tiles.current_storage")}
          </div>
          <div className="dc__convention__tile__value">
            {currentStorage ? formatGb(currentStorage.gb) : "-"}
          </div>
        </div>
        <div className="dc__convention__tile">
          <div className="dc__convention__tile__label">
            {t("convention.tiles.previous_fee")}
          </div>
          <div className="dc__convention__tile__value">
            {previousFee === null ? "-" : formatEur(previousFee)}
          </div>
        </div>
        <div className="dc__convention__tile">
          <div className="dc__convention__tile__label">
            {t("convention.tiles.current_fee")}
          </div>
          <div className="dc__convention__tile__value">
            {currentFee === null ? "-" : formatEur(currentFee)}
          </div>
        </div>
      </div>

      <div className="dc__convention__controls">
        <div className="dc__convention__segmented">
          {tabs.map((tab) => (
            <Button
              key={tab.id}
              size="small"
              color="brand"
              variant={selectedServiceId === tab.id ? "primary" : "secondary"}
              aria-pressed={selectedServiceId === tab.id}
              onClick={() => setServiceId(tab.id)}
            >
              {tab.label}
            </Button>
          ))}
        </div>
        <div className="dc__convention__segmented">
          {GRANULARITIES.map((value) => (
            <Button
              key={value}
              size="small"
              color="brand"
              variant={granularity === value ? "primary" : "secondary"}
              aria-pressed={granularity === value}
              onClick={() => setGranularity(value)}
            >
              {t(`convention.granularity.${value}`)}
            </Button>
          ))}
        </div>
        <div className="dc__convention__segmented">
          {UNITS.map((value) => (
            <Button
              key={value}
              size="small"
              color="brand"
              variant={unit === value ? "primary" : "secondary"}
              aria-pressed={unit === value}
              onClick={() => setUnit(value)}
            >
              {t(`convention.unit.${value}`)}
            </Button>
          ))}
        </div>
      </div>

      <div className="dc__convention__chart">{renderChart()}</div>
    </Container>
  );
};

export const Route = createFileRoute("/operators/$operator_id/convention")({
  component: ConventionPage,
});
