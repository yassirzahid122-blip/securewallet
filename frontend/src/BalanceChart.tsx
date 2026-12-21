import { useId } from "react";

import type { BalancePoint } from "./ledger";
import { formatMad } from "./money";
import { usePrivacy } from "./ui";
import { locale, t } from "./i18n";

const WIDTH = 320;
const HEIGHT = 84;
const PAD = 6;

/**
 * The balance over the last days, drawn as SVG by hand: a line and a soft area under it.
 * No chart library: it's one path, and a library would weigh more than the whole app.
 * Floats are fine here, they only place pixels; the amounts themselves stay integers.
 */
export function BalanceChart({ points }: { points: BalancePoint[] }) {
  const { hidden } = usePrivacy();
  const gradient = useId();
  const first = points[0];
  const last = points.at(-1);
  if (!first || !last || points.length < 2) return null;

  const balances = points.map((p) => p.balance);
  const low = Math.min(...balances);
  const high = Math.max(...balances);
  const span = high - low || 1; // a flat line still needs a scale
  const x = (i: number) => PAD + (i / (points.length - 1)) * (WIDTH - 2 * PAD);
  const y = (balance: number) => PAD + (1 - (balance - low) / span) * (HEIGHT - 2 * PAD);

  const line = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.balance).toFixed(1)}`).join(" ");
  const area = `${line} L${x(points.length - 1).toFixed(1)} ${HEIGHT} L${x(0).toFixed(1)} ${HEIGHT} Z`;
  const days = String(points.length);
  const label = hidden
    ? t("Balance chart for the last {days} days", { days })
    : t("Balance over the last {days} days, from {first} to {last}. Lowest {low}, highest {high}.", {
        days,
        first: formatMad(first.balance),
        last: formatMad(last.balance),
        low: formatMad(low),
        high: formatMad(high),
      });

  return (
    <figure className="balance-chart">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" role="img" aria-label={label}>
        <defs>
          <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="var(--saffron)" stopOpacity="0.35" />
            <stop offset="1" stopColor="var(--saffron)" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={area} fill={`url(#${gradient})`} />
        <path d={line} className="chart-line" vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption aria-hidden="true">
        <span>{first.day.toLocaleDateString(locale(), { day: "numeric", month: "short" })}</span>
        <span>{t("Last {days} days", { days })}</span>
        <span>{t("Today")}</span>
      </figcaption>
    </figure>
  );
}
