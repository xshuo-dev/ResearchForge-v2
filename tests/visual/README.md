# Visual baseline (Playwright)

Screenshots and contrast checks for the shared workbench UI. They render the
**replay workbench** from the web build (`/#/dashboard` …), which uses checked-in
sample data — no sidecar, no credentials, no network.

## Run

```powershell
npm run build:web            # the server serves apps/web/dist
npm run test:visual          # compare against tests/visual/__screenshots__
npm run test:visual:update   # regenerate baselines after an intended UI change
```

If the Playwright browsers are not downloaded on this machine, point at an
existing Chromium instead of downloading one:

```powershell
$env:RF_CHROMIUM_PATH = "$env:LOCALAPPDATA\ms-playwright\chromium-1255\chrome-win64\chrome.exe"
npm run test:visual
```

`RF_VISUAL_PORT` overrides the static server port (default `4318`).

## What is covered

| Spec | Purpose |
|------|---------|
| `workbench.visual.spec.ts` | Smoke-renders every sidebar route; pixel snapshots for dashboard / projects / literature / evidence / thesis / writing in both themes |
| `theme-contrast.spec.ts` | Dark and light token cascade: background luminance, contrast ratios for `--text`, `--text-dim`, `--text-mute` and the status colours, `data-theme` applied to shell + document |

## Adding a baseline

1. Change the UI.
2. `npm run test:visual:update`.
3. Review the new PNGs in `tests/visual/__screenshots__/` before committing — an
   updated baseline is a claim that the change was intended.

Baselines are committed on purpose; `test-results/`, `playwright-report/` and
`blob-report/` are ignored.
