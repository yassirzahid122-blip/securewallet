import { useEffect, useState } from "react";

import { Amount } from "./Amount";
import { type Api, type Insights, problem } from "./api";
import { monthLabel, shiftMonth, thisMonth } from "./dates";
import { Icon } from "./Icon";
import { formatMad } from "./money";
import { usePrivacy } from "./ui";
import { formatNumber, msg, t, tp } from "./i18n";

/**
 * Where the money went in one month, across all your accounts. Categories come from the
 * API's readable keyword rules on payment notes; moves between your own accounts aren't
 * counted, because putting money in savings isn't spending it.
 */
/** The API's category names (app/services/insights.py), listed so they're translated. */
export const CATEGORIES = [
  msg("Housing"),
  msg("Transport"),
  msg("Bills"),
  msg("Food and drink"),
  msg("Going out"),
  msg("Gifts"),
  msg("Shopping"),
  msg("Other people"),
];

export function InsightsPage({ api }: { api: Api }) {
  const privacy = usePrivacy();
  const [month, setMonth] = useState(thisMonth());
  const [data, setData] = useState<Insights | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    setData(null);
    api.insights(month).then(
      (result) => current && (setData(result), setError("")),
      (caught: unknown) => current && setError(problem(caught)),
    );
    return () => {
      current = false; // a slow answer for the month before doesn't overwrite this one
    };
  }, [api, month]);

  const latest = month >= thisMonth();
  const largest = Math.max(1, ...(data?.categories.map((c) => c.amount) ?? []));

  return (
    <div className="page insights-page">
      <header className="greeting">
        <h1>{t("Insights")}</h1>
        <p>{t("What came in, what went out, and where it went.")}</p>
      </header>
      <div className="month-picker" role="group" aria-label={t("Month")}>
        <button type="button" className="icon-button" aria-label={t("Previous month")} onClick={() => setMonth(shiftMonth(month, -1))}>
          <Icon name="back" size={18} />
        </button>
        <h2 aria-live="polite">{monthLabel(month)}</h2>
        <button
          type="button"
          className="icon-button"
          aria-label={t("Next month")}
          disabled={latest}
          onClick={() => setMonth(shiftMonth(month, 1))}
        >
          <Icon name="chevron" size={18} />
        </button>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!data && !error && <p className="muted">{t("Adding it up…")}</p>}
      {data && (
        <div className="page-columns">
          <section className="panel" aria-labelledby="where-heading">
            <h2 id="where-heading">{t("Where the money went")}</h2>
            {data.categories.length === 0 ? (
              <p className="muted empty-inline">{t("No money went out in {month}.", { month: monthLabel(month) })}</p>
            ) : (
              <ul className="category-bars">
                {data.categories.map((category) => {
                  const share = Math.round((category.amount / data.money_out) * 100);
                  return (
                    <li key={category.name} title={`${t(category.name)}: ${formatMad(category.amount)}, ${formatNumber(share)}%`}>
                      <span className="category-name">
                        <b>{t(category.name)}</b>
                        <span className="muted small">
                          {tp(category.count, "{count} payment, {share}%", "{count} payments, {share}%", {
                            share: formatNumber(share),
                          })}
                        </span>
                      </span>
                      <Amount centimes={category.amount} />
                      <span className="category-track" aria-hidden="true">
                        {/* Hidden amounts hide the bars too: their length would give the figures away. */}
                        {!privacy.hidden && (
                          <span className="category-bar" style={{ width: `${(category.amount / largest) * 100}%` }} />
                        )}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
          <aside className="summary" aria-label={t("{month} totals", { month: monthLabel(month) })}>
            <div className="summary-tile in">
              <span className="tile-icon">
                <Icon name="in" size={18} />
              </span>
              <span className="tile-label">{t("Money in")}</span>
              <span className="tile-value">
                <Amount centimes={data.money_in} />
              </span>
            </div>
            <div className="summary-tile out">
              <span className="tile-icon">
                <Icon name="out" size={18} />
              </span>
              <span className="tile-label">{t("Money out")}</span>
              <span className="tile-value">
                <Amount centimes={data.money_out} />
              </span>
            </div>
            <div className="summary-tile neutral">
              <span className="tile-icon">
                <Icon name="chart" size={18} />
              </span>
              <span className="tile-label">{data.money_in >= data.money_out ? t("Left over") : t("Spent more than came in")}</span>
              <span className="tile-value">
                <Amount centimes={Math.abs(data.money_in - data.money_out)} />
              </span>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
