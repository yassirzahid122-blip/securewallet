import { t } from "./i18n";
import { decimalMark, formatMad, moneyParts } from "./money";
import { usePrivacy } from "./ui";

type Props = { centimes: number; size?: "hero" | "inline"; signed?: boolean };

/**
 * An amount with the centimes set smaller, so the dirhams read first. When the person
 * has hidden their amounts, every Amount shows dots instead, in one place.
 */
export function Amount({ centimes, size = "inline", signed = false }: Props) {
  const { hidden } = usePrivacy();
  if (hidden) {
    return (
      <span className={`money money-${size} masked`} aria-label={t("Amount hidden")}>
        <span aria-hidden="true">
          ••••
          {size === "hero" && <span className="currency">MAD</span>}
        </span>
      </span>
    );
  }
  const { sign, dirhams, centimes: cents } = moneyParts(centimes);
  const plus = signed && centimes > 0 ? "+" : "";
  return (
    // dir="ltr": in Arabic text the sign, digits and MAD keep their order (−120,00 MAD).
    <span className={`money money-${size}`} dir="ltr" aria-label={plus + formatMad(centimes)}>
      <span aria-hidden="true">
        {plus}
        {sign}
        {dirhams}
        <span className="cents">
          {decimalMark()}
          {cents}
        </span>
        {size === "hero" && <span className="currency">MAD</span>}
      </span>
    </span>
  );
}
