import { formatMad, moneyParts } from "./money";

type Props = { centimes: number; size?: "hero" | "inline" };

/** An amount with the centimes set smaller, so the dirhams read first. */
export function Amount({ centimes, size = "inline" }: Props) {
  const { sign, dirhams, centimes: cents } = moneyParts(centimes);
  return (
    <span className={`money money-${size}`} aria-label={formatMad(centimes)}>
      <span aria-hidden="true">
        {sign}
        {dirhams}
        <span className="cents">.{cents}</span>
        {size === "hero" && <span className="currency">MAD</span>}
      </span>
    </span>
  );
}
