import { existsSync } from "node:fs";
import path from "node:path";

/**
 * Pixel baselines are per-platform.
 *
 * Chromium rasterises text with the host's font stack and subpixel antialiasing, so a
 * PNG captured on Windows can never match the same page on macOS or Linux. Playwright's
 * `snapshotPathTemplate` already writes them under `{platform}`; this helper turns
 * "this OS has no baseline yet" into an explicit, explained skip instead of a red
 * failure that says nothing about the UI.
 *
 * Returns a skip reason, or null when the current platform has baselines.
 */
export function missingBaseline(): string | null {
  const directory = path.join(__dirname, "__screenshots__", process.platform);
  if (existsSync(directory)) return null;
  return (
    `no pixel baseline for ${process.platform}: run "pnpm run test:visual:update" ` +
    "on this platform to create one, then commit tests/visual/__screenshots__/" +
    process.platform
  );
}
