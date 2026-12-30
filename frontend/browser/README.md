# Browser regression tests

From `frontend/` with Node 24 and npm, install the locked dependencies and Chromium, then run the suite.

```sh
npm ci
npx playwright install chromium
npm run test:browser
```

To use an installed Chromium or Chrome instead, set `BROWSER_EXECUTABLE` to its absolute executable path. Each test starts a fresh browser context. The runner starts Vite on loopback, intercepts the API and logo requests, and closes the browser and server afterward. No backend or accounts are needed.

The guest flow checks search focus, keyboard navigation, range selection, forecasts, projections, reload and protected history at 320 and 1440 CSS pixels in both themes. Layout checks compare visible text rectangles across elements and detect horizontal overflow. They exclude hidden text and chart tooltips. The suite also checks HTTP 429 recovery, account switching, note focus and cancellation of history deletion. Unexpected requests, console errors and uncaught exceptions fail the run.

The fixtures exercise the client contract. Database isolation, real email and provider calls, native mobile devices, other browser engines, chart pixel accuracy and screen readers require separate verification.
