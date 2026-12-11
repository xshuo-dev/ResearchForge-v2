import { useEffect, useState } from "react";

/**
 * ResearchForge brand components (Scheme D - Academic Publishing).
 *
 * `BrandMark` renders the standalone open-book / hexagon mark, `BrandWordmark`
 * renders the "ResearchForge" wordmark, and `BrandLogo` combines them.
 *
 * The mark is authored as inline SVG so it stays crisp at every size and needs
 * no external asset at runtime. Palettes are resolved from the `variant`:
 *   - `dark`  -> ivory book pages on a dark surface (used on the near-black shell)
 *   - `light` -> navy book pages for light surfaces
 *   - `auto`  -> follows `prefers-color-scheme`
 */

export type BrandVariant = "light" | "dark" | "auto";

const PALETTE = {
  // Brand colour. The product chrome stays black-and-white; the mark and the
  // "Forge" half of the wordmark are the only coloured elements, which is what
  // makes them stand out at a glance.
  navy: "#0B1F3A",
  blue: "#2F6FED",
  ivory: "#FFFFFF",
  gold: "#3B82F6",
  teal: "#14B8A6",
} as const;

interface Palette {
  book: string;
  spine: string;
  text: string;
}

function resolvePalette(variant: Exclude<BrandVariant, "auto">): Palette {
  // `dark` renders for dark rails, `light` for light rails. The book pages use
  // the surface-contrast colour; the hexagon ring and the wordmark accent keep
  // brand blue in both, so the mark reads as one identity everywhere.
  return variant === "dark"
    ? { book: PALETTE.ivory, spine: PALETTE.navy, text: PALETTE.ivory }
    : { book: PALETTE.navy, spine: PALETTE.ivory, text: PALETTE.navy };
}

/** The mark follows the product brand token, so it passes contrast on both rails. */
const RING = "var(--brand)";
const CORE = "var(--brand)";
const ACCENT_TEXT = "var(--brand)";

function usePrefersDark(): boolean {
  const [dark, setDark] = useState<boolean>(() => {
    if (typeof window === "undefined" || !window.matchMedia) return true;
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  });

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mql = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (e: MediaQueryListEvent) => setDark(e.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);

  return dark;
}

interface BrandBaseProps {
  size?: number;
  variant?: BrandVariant;
  className?: string;
}

/** The standalone open-book / hexagon mark. */
export function BrandMark({ size = 32, variant = "dark", className }: BrandBaseProps) {
  const prefersDark = usePrefersDark();
  const isDark = variant === "auto" ? prefersDark : variant === "dark";
  const palette = resolvePalette(isDark ? "dark" : "light");
  const id = `rf-mark-${isDark ? "d" : "l"}`;

  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="192 184 640 640"
      role="img"
      aria-label="ResearchForge"
      fill="none"
    >
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" style={{ stopColor: RING }} />
          <stop offset="100%" style={{ stopColor: "var(--brand-2)" }} />
        </linearGradient>
      </defs>
      {/* open book: two page leaves + spine */}
      <path
        d="M512 812 L288 640 L288 472 L512 640 Z"
        fill={palette.book}
        stroke={palette.spine}
        strokeWidth="10"
        strokeLinejoin="round"
      />
      <path
        d="M512 812 L736 640 L736 472 L512 640 Z"
        fill={palette.book}
        stroke={palette.spine}
        strokeWidth="10"
        strokeLinejoin="round"
      />
      <path d="M512 640 L512 812" stroke={palette.spine} strokeWidth="14" strokeLinecap="round" />
      {/* research core: gold hexagon ring with blue inner hex */}
      <polygon
        points="512,196 642,266 642,438 512,510 382,438 382,266"
        fill={`url(#${id})`}
      />
      <polygon points="512,270 579,304 579,376 512,410 445,376 445,304" style={{ fill: CORE }} />
    </svg>
  );
}

/** The "ResearchForge" wordmark. */
export function BrandWordmark({
  size = 16,
  variant = "dark",
  className,
}: BrandBaseProps) {
  const prefersDark = usePrefersDark();
  const isDark = variant === "auto" ? prefersDark : variant === "dark";
  const palette = resolvePalette(isDark ? "dark" : "light");

  return (
    <span
      className={className}
      style={{
        display: "inline-flex",
        alignItems: "baseline",
        fontFamily:
          '-apple-system, "Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", sans-serif',
        fontSize: size,
        fontWeight: 700,
        letterSpacing: "0.5px",
        color: palette.text,
        lineHeight: 1,
        whiteSpace: "nowrap",
      }}
    >
      <span style={{ color: palette.text }}>Research</span>
      <span style={{ color: ACCENT_TEXT }}>Forge</span>
    </span>
  );
}

interface BrandLogoProps extends BrandBaseProps {
  showWordmark?: boolean;
}

/** Mark + wordmark combined, laid out horizontally. */
export function BrandLogo({
  size = 32,
  variant = "dark",
  showWordmark = true,
  className,
}: BrandLogoProps) {
  return (
    <span className={className} style={{ display: "inline-flex", alignItems: "center" }}>
      <BrandMark size={size} variant={variant} />
      {showWordmark ? <BrandWordmark size={Math.round(size * 0.42)} variant={variant} /> : null}
    </span>
  );
}

export default BrandLogo;
