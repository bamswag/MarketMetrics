# Verification and release evidence

Testing records the exact SHA or base SHA plus identifiable diff, environment, scope, commands, results, independent reviewers and gaps. Link the evidence from the [roadmap](roadmap.md). For each check use passed, failed, blocked or unverified. Record publication, deployment and owner acceptance separately. Reuse evidence only when revision, scope and environment match and required independent reviews are satisfied.

## V-01 production baseline

The [GitHub run, attempt 4](https://github.com/bamswag/MarketMetrics/actions/runs/45166731921/attempts/4) reports success for `05684e89fc8432d80fb0428cf029363117cf8cf5` on main. The frontend chart tests, production build and backend tests passed. The OVH deployment step and public health check passed. This is historical evidence for that revision. Independent review, browser coverage, PostgreSQL regression tests and owner acceptance are unrecorded here.

## V-02 MM-01 cache eviction

Testing independently reviewed base `05684e89fc8432d80fb0428cf029363117cf8cf5` plus `git diff -- app` SHA-256 `570b204d2d84165bdb34a0ecad5c0e5a2beb3b0e3730e932a703be93c9fc6f2c`. All 158 backend tests and diff checks passed. Matched Python 3.9 runs used fresh processes, fixed hash seed and identical project data. Across 40 synthetic cycles per scenario, expiry and overflow medians fell from 1.505–1.788 ms to 0.00138–0.128 ms and p95 from 1.575–2.229 ms to 0.00158–0.175 ms. Warm medians changed by at most 0.5 µs.

TTL, capacity, timestamp ordering, ties, lock cleanup, returned values and copy behaviour passed. Each cache made one mocked call across 32 concurrent cold requests and a warm hit. Eviction during an active close-history refresh removed its lock and caused two provider calls on both revisions.

Close expiry retained 6.48 → 123.88 KiB after clearing at cycle 40, with 121.98 KiB retained by cycle 10 on the candidate. Peak traced memory was about 3.13 MiB on both. Peak RSS varied between runs. Long-term retention and production impact remain unverified.

The parent and app diff SHA-256 of [b7586ebc](https://github.com/bamswag/MarketMetrics/commit/b7586ebc532327dc736bae07eedc747f7135b22a) match the independently reviewed candidate. See the [roadmap](roadmap.md#mm-01-cache-eviction-latency) for acceptance and [follow-up issues](roadmap.md#mm-01-follow-up-issues).

## V-03 MM-02 account email latency

Testing verified base `ea0bbfe089cd4071b9b0ea60508d8f8f5f7231e3` plus `git diff -- app/main.py app/services/email.py tests/test_auth.py` SHA-256 `c4baede1f0ab9d11979b8fc9107a933bdf5f160fe7869c52395fe57f58ddc91d`. All 159 backend tests and diff checks passed. Revised logs omitted the address embedded in the provider message ID and the failure token. Empty and JSON-object responses succeeded. Malformed JSON, arrays and null returned failure. Local Uvicorn graceful shutdown completed one simulated registration send and returned HTTP 201 before closing the client.

The original review covered pooling, saturation recovery, transactions, tokens and shared callers. Forced closure can interrupt a send. The earlier timing results in the roadmap apply to the prior candidate. The revised benchmark, production latency and shutdown within the deployment deadline remain unverified. Owner acceptance pending.

## V-04 MM-03 fuzzy search latency

Testing verified base `de4cd4914e64e251201ea4818c7cf4f7021e1a7c` plus `git diff -- app/services/search.py tests/test_search.py` SHA-256 `f7a902c5082a313666245298b32da2a870999a65a99e54e4fd5495e86827e19d`. All 161 backend tests and diff checks passed. Distances and scores matched across 10,000 randomized cases. Ordered results, eligibility, refresh, API responses and mock provider calls matched. Readiness checked 75 candidates and returned the first 50 eligible results in rank order.

Independent runs used 20 samples per scenario with mocked readiness. Median / p95 in ms, baseline → candidate.

| Scenario | 115 local entries | 2,000 synthetic entries |
| --- | --- | --- |
| Typo scoring (`applle`) | 2.63 / 3.66 → 0.79 / 0.79 | 87.75 / 89.72 → 24.84 / 24.99 |
| Long unmatched query | 6.86 / 7.09 → 0.28 / 0.29 | 248.80 / 251.61 → 6.39 / 6.47 |
| Unrelated request behind four typo searches | 11.51 / 11.87 → 4.30 / 4.40 | 353.76 / 380.55 → 101.05 / 102.34 |

CPU tracked wall time. Peak traced memory held at 6.8 KiB locally and 450.2 KiB on the large fixture. Short prefix timings changed little. Scoring remains synchronous. Production and live provider timing remain unverified. Owner accepted this candidate in Feature Implementation.

## V-05 MM-04 mobile redesign

Base `badbc39c1fbe4ea59ec1dc1b33469265cd011dfd`. Tracked diff SHA-256 `066fafeec69baaceb40d8c7871db537c8ec979ef65774787552330b5db7563d3` for `git diff -- frontend/index.html frontend/src/components/SideNav.tsx frontend/src/main.tsx frontend/src/pages/LandingPage.tsx frontend/src/pages/AdminUsersPage.tsx frontend/src/styles/pages/AdminPages.css frontend/src/components/TopResultCard.tsx`. Untracked `frontend/src/styles/mobile.css` SHA-256 `7238aa47f8215e4a9392085caf65989eb2ba6653a9a1ed06e4648315fc1d1c5c`.

Feature Implementation reports build, seven tests and diff checks passed. Lint matched the baseline of 29 errors and 14 warnings. Testing independently matched both hashes, checked whitespace and used Chrome with mocked data. In both themes at 320, 390, 430, 844 and 1280 px, Tab and Shift+Tab stayed inside the admin dialog. Escape and Cancel restored focus without requests. Confirm sent one status request. At all three phone widths, taps showed unclipped search tooltips without navigation. Other card areas opened the instrument. Desktop mouse and keyboard navigation passed. No console errors appeared in the recheck.

The full route matrix and independent build, tests and lint covered an earlier candidate. Real devices, live data, alert editing, role restrictions, full desktop visual parity and exhaustive states remain unverified. Owner accepted V-05 in Feature Implementation and requested commit and push only.

## V-06 MM-05 guest simulations and forecasts

Testing verified base `3addc2bb644b7a6ecf40d2a4f98cd065cc5c1dd5` plus `git diff -- app frontend/src tests` SHA-256 `46ec0ca9efce5c319bf848d81048bd38acfe2fee05ea0fb76357856e5ffc2013`. All 165 backend tests and diff checks passed. Disposable SQLite checks confirmed guest runs left no history and only signed-in projections saved. History access and modification remained protected across accounts. Invalid, duplicate, inactive and expired credentials blocked execution. Database lookup and save failures surfaced without guest fallback. Both user types shared forecast and projection capacity, with HTTP 429 and Retry-After of two seconds when busy.

Mocked Chrome checks at 320 and 1280 px passed for instrument and direct links, reload, sign-in, history reruns and account switching. Guest inputs reset on reload. Sign-in caused no replay. Browser storage contained no guest inputs or results. A signed-in 401 redirected to login without retrying as guest. Feature Implementation reported seven frontend tests and build passed, with lint at the baseline of 29 errors and 14 warnings. Live providers, production and real devices remain unverified. Owner acceptance pending.

## V-07 MM-06 signed-in calculation errors

Testing verified base `5a5445202e095a367ce90fb4ce482aac9c46271c` plus `git diff -- frontend/src/lib/api.ts frontend/src/pages/ForecastPage.tsx frontend/src/pages/GrowthProjectionPage.tsx` SHA-256 `93d576a29caa83814a4f031cae9e96622d11c28099aeba802f426e33c3ca0fcb` and untracked `frontend/src/lib/calculations.test.ts` SHA-256 `584f52ee1f6ce769718cb9d06ed228383ff0d3071592cf80406da58169837103`. All 14 frontend tests and whitespace checks passed.

Guest and signed-in browser checks preserved initial and paired projection edits. Late responses left the latest result intact. New edits cancelled pending retries. Forecast and projection retried HTTP 429 once and offered manual recovery if still busy. Signed-in 401 redirected to login. Disposable API checks passed for calculation parity, signed-in projection saves, isolation, failed writes and capacity recovery. Missing history returned 400 for forecast and projection and 502 for standalone simulation. Missing model returned 503.

Feature Implementation reported 165 backend tests and build passed, with lint at 29 errors and 13 warnings. Browser cancellation can leave server work running. The original production errors and live provider behaviour remain unverified. Owner accepted V-07 in GitHub.

Published at `5b728eef03dc28125ad39a4177202c938661bb7f`. [Push CI passed on attempt 3](https://github.com/bamswag/MarketMetrics/actions/runs/52148218320/attempts/3) after heartbeat gaps of 112 and 135 ms. Manual deployment validation failed on [attempt 1](https://github.com/bamswag/MarketMetrics/actions/runs/52149769763/attempts/1) and [attempt 2](https://github.com/bamswag/MarketMetrics/actions/runs/52149769763/attempts/2). Frontend tests and build passed. The forecast event-loop test at tests/test_forecasting.py:164 failed with gaps of 110.87 and 110.28 ms against a strict limit below 100 ms. OVH was skipped twice. Cause open under MM-06-F1.

## V-08 MM-06-F1 forecast timing

Testing verified base `5b728eef03dc28125ad39a4177202c938661bb7f` plus `git diff -- app/forecasting/training.py tests/test_forecasting.py` SHA-256 `47d89675b0335a458022e47e2fc5ccd4ed4b18461b0b85f83bc7be17a21a770a`. All 166 backend tests and diff checks passed on macOS Python 3.12.10. The strict limit remains below 100 ms.

Across 16 matched runs per revision, median and maximum heartbeat gaps fell from 49.6 and 78.7 ms to 12.1 and 25.4 ms. With two competing CPU workloads, the maximum across ten runs per revision fell from 82.9 to 13.0 ms. Deliberately blocking the loop produced 106.3 and 109.3 ms gaps. Full responses matched for Random Forest, HistGradientBoosting and Ridge at 1, 5, 10 and 90 days. Ridge warnings occurred during fixture fitting before inference. Capacity and guest-history checks passed. Local probes are in `/tmp/mm06f1-review.EjNViG/`.

The V-07 CI failures remain unexplained and were not reproduced locally. Cold imports in CI, runner timing and live performance remain unverified. Owner accepted V-08 in Feature Implementation and authorised publication and OVH deployment after successful CI.

The parent and diff SHA-256 of [6dae875 on main](https://github.com/bamswag/MarketMetrics/commit/6dae8753516cd9c527ce5fb9abb19381e6e7c1be) match V-08. [Push CI passed on the first attempt](https://github.com/bamswag/MarketMetrics/actions/runs/52153110119).

[Manual deployment validation](https://github.com/bamswag/MarketMetrics/actions/runs/52153447488) passed frontend tests and build. One of 166 backend tests failed. The maximum heartbeat gap reached 143.43 ms in [test_model_loading_and_forecast_cpu_do_not_block_the_event_loop](../tests/test_forecasting.py#L175), exceeding the strict limit below 100 ms. OVH was skipped. Production stayed unchanged and the post-deployment health check did not run.

The cause remains unknown. The owner requested investigation only. Keep the strict limit and obtain separate approval for any fix, publication or deployment.

Published at `6dae8753516cd9c527ce5fb9abb19381e6e7c1be`. [Push CI passed](https://github.com/bamswag/MarketMetrics/actions/runs/52153110119) on the first attempt. [Manual validation](https://github.com/bamswag/MarketMetrics/actions/runs/52153447488) passed frontend tests and build, then failed one of 166 backend tests. The forecast heartbeat gap at tests/test_forecasting.py:175 was 143.43 ms against the strict limit below 100 ms. OVH and post-deployment health checks were skipped. Cause unknown.

## V-09 MM-06-F1 forecast worker

Testing verified base `6dae8753516cd9c527ce5fb9abb19381e6e7c1be` plus `git diff -- app/api/routes/forecasts.py app/forecasting/training.py app/main.py tests/test_forecasting.py` SHA-256 `7e41b67c8c1948aae50034c56e676f61ed2ad681fa266ed39deb2628976bbe3d`. New `app/forecasting/worker.py` SHA-256 `794bcdcb5b8870f71d3f32d101e77e8df60a6bde33fb580ae18e3fc24bb7e170`, new-file diff SHA-256 `31c9920596e6213fb6a056871a3996a880df92acafd9b672b70f6e88849e01e1`. All 168 backend tests passed twice in normal order on macOS Python 3.12.10. Whitespace checks passed.

The active OVH model and local `forecast_20260403_231157/model.joblib` matched SHA-256 `1b493be09c4eb64dd33ba6a2bd431eff6347c50c5ee79722ab9f75306eed8e25`. Full responses matched at 1, 5, 10 and 90 days and across 24 synthetic comparisons. For 90 days the largest heartbeat gap fell from 270.1 to 21.3 ms. Cold requests rose from 1,157 to 1,455 ms and warm requests fell from 289–326 to 239–264 ms. Three staged collections of 112–113 ms yielded a maximum API gap of 34.7 ms. Both deliberate blocking controls failed the strict 100 ms check. Capacity, cancellation, crash recovery, shutdown, restart, model switching and guest privacy passed.

Local peak RSS was 87.2 MiB API plus 220.0 MiB worker. Shared pages can overlap. OVH had 2,901 MiB available of 3,814 MiB, zero swap in use and no app-specific cap. The owner accepted V-09 in Roadmap Organisation and authorised commit, push to main and OVH deployment after CI passes.

GitHub published the five approved files at `c258eeda7a14e0eccee2e0ca4bf6095546674430`. [Push CI](https://github.com/bamswag/MarketMetrics/actions/runs/52180570137) and [manual release validation](https://github.com/bamswag/MarketMetrics/actions/runs/52180904952) passed. The release passed all 168 backend tests including the strict heartbeat check, frontend tests and build. OVH migration, rebuild and restart succeeded. GitHub confirmed public health returned HTTP 200 with database healthy.

## V-10 MM-07 mobile readability

Testing verified base `c258eeda7a14e0eccee2e0ca4bf6095546674430` plus the 15-file `git diff -- frontend/src` SHA-256 `bd88d9021727892dcd004ee8974cbd7fd4ae15a68e131c64774338c4dfdc3400`. All 850 layout checks across 25 route cases in both themes passed without text collisions, clipping or page overflow. Coverage included 320–1440 px, landscape, both sides of 980 and 1180 px and 200% root text. All 33 loading, empty and error checks passed. Movers and alert overlaps resolved. Touch tooltips and axis labels passed at 320, 390 and 430 px. Keyboard focus, menus and dialogs passed.

All 14 frontend tests, TypeScript, build and diff checks passed. Lint matched the baseline of 29 errors and 13 warnings. Chrome emulation used synthetic data. Native devices, browser zoom, live data and all overlay combinations remain unverified.

The owner accepted V-10 in GitHub. The published diff at `bc435d0d3d381b5782a406f50eed2bc68246c85d` matched the reviewed revision. [Push CI](https://github.com/bamswag/MarketMetrics/actions/runs/52187520891) and [OVH release](https://github.com/bamswag/MarketMetrics/actions/runs/52187816070) passed. GitHub reported 168 backend tests, frontend tests, production build, migration, rebuild and restart passed. Public health returned HTTP 200 with database healthy.

## V-11 MM-08 safe backend errors

Testing verified base `bc435d0d3d381b5782a406f50eed2bc68246c85d` plus `git diff -- app tests` SHA-256 `37bf4f7c5bbe36307d8f73f137cdc4d3d5bc579d887f51d1cc3856b33fddb43c`, new `app/core/errors.py` SHA-256 `caea8a84e74ca9ec9066abfd958524a34897c25cd7ecc1d9d8c1dcfab457ed8a` and `tests/test_safe_errors.py` SHA-256 `712f5c9e9d97ede8d11d04968fdf8f3670433ae60050d3098023165554009da9`. All 176 backend tests, 14 frontend tests and whitespace checks passed.

Synthetic markers stayed out of HTTP errors, validation responses, redirects, WebSocket errors and Uvicorn server logs at INFO and DEBUG. The test client's separate DEBUG logger recorded its own WebSocket URL. Authentication, provider failures, quote backoff, recovery and closures 1011 and 1013 passed. Forecast and projection retained two-second Retry-After headers, one retry and cancellation. Caddy logging, live providers and production remain unverified. Owner acceptance pending.

## V-12 MM-08-F1 Caddy access logs

Testing validated the exact Caddyfile at base `bc435d0` with Compose image `caddy:2-alpine` v2.11.9. Diff SHA-256 `b8a21ebea2fb54f68637859b2ce93bc880df83015c5f89f6ec9eaa66d0a2e7ed`. The isolated HTTP fixture changed only listener scheme, port and upstream address. Both hosts preserved paths, queries, headers, redirects and security headers. Access and runtime logs omitted synthetic reset, verification, OAuth, authorization, cookie, referrer and redirect markers. Method, status, duration and byte counts remained for 200, 307, 500 and 502 including upstream failure. Probe at `/tmp/mm08caddy.POqteb/check.sh`. Production TLS and active rules remain unverified. Release requires explicit reload or recreation and active configuration verification.

## V-13 MM-09 chart readiness recovery

Testing matched base `bc435d0d3d381b5782a406f50eed2bc68246c85d` plus `git diff -- app/services/chart_readiness.py app/services/market_overview.py tests/test_chart_readiness.py tests/test_movers.py` SHA-256 `82d5ed310bdbbfc8d82b7444cba805d6edd03a4b698055d72fc075518bb0747b`. All 178 combined backend tests and 42 focused tests passed, including isolated checks. Persistent outages may increase retries. Live provider behaviour remains unverified. Owner acceptance pending.

## V-14 MM-01-F2 duplicate history requests

Testing verified base `bc435d0d3d381b5782a406f50eed2bc68246c85d` plus `git diff -- app/services/price_history.py tests/test_price_history.py` SHA-256 `f95d695074dd8179e53a38a44506ec3cb3bfde676c55d958d978c463bcb6194a`. Expiry and overflow during active refresh each caused two provider calls for closes, bars and earliest dates on the baseline. All six cases made one call on the candidate.

Five focused tests and 171 backend tests passed in isolation with frontend assets. Diff check passed. The 40-caller cancellation and handoff checks, parallel independent keys, warm hits and 300 failed keys per cache passed without idle locks. Disposable probes at `/tmp/mm01f2-independent-bc435d0.py` and `/tmp/mm01f2-review.4ZIN6O/probe.py`. Live behaviour unverified. Acceptance pending.

## V-15 MM-10 instrument history downloads

Testing matched base `73439b2b0c0b0fc68a74561393a0c01ce8a94bad` and the four-file diff SHA-256 `be3f648f33292f6ad4dca45724baad41902d8271a71cda3c1a3b8ca005b7374d`. All 183 backend tests and 193 comparisons passed, including metadata, fallback, MAX, OHLC and summaries. Twenty-eight concurrent requests shared one quote, one earliest-date lookup and one full fetch. Expiry and provider recovery passed.

With 5,200 synthetic bars, warm 1M median fell from 3.07 to 0.20 ms with zero provider calls. Cold requests still made three calls and transferred 522,127 fixture bytes. A selected-only fetch lost exact history counts. A metadata-only inactive-to-active probe retained a negative result until refresh with route catalogue metadata held constant. Normal catalogue updates and live provider behaviour remain unverified. Owner acceptance pending.

## MM-11 documentation checks

Documentation compared the working tree with GitHub main at `73439b2b0c0b0fc68a74561393a0c01ce8a94bad` using `git ls-remote` and `git ls-tree`. GitHub has older versions of the three guides. AGENTS.md, docs/, the browser suite and the frontend workflow are local additions. The production workflow validates pushes and gates deployment on manual dispatch from main.

On macOS, Node 24.22.2 passed 14 Vitest tests and seven browser tests using installed Chrome and a loopback Vite server. Testing independently reviewed the original five browser files. See the [handoff record](roadmap.md#handoff-receipts). Documentation checked the frontend CI instructions against the local workflow. Hosted CI and independent review of the expanded candidate remain pending.

The [backend command](../README.md#running-tests) passed 183 tests with Python 3.12.10 and disposable SQLite in the working tree containing MM-10. This checks the instructions. [V-15](#v-15-mm-10-instrument-history-downloads) holds the separate MM-10 review.

## Checks for new work

- Run `git diff --check` and check local links for documentation. For untracked files check whitespace separately.
- Follow the [production validation commands](../.github/workflows/deploy-production.yml) for backend tests, frontend tests and build. Use the [local guide](../README.md#running-tests) and [frontend guide](../frontend/README.md#testing). For browser and lint checks use the [frontend workflow](../.github/workflows/frontend.yml). Record lint totals, fatal errors and the baseline separately. Distinguish local results from hosted runs.
- Match independent reviews to risk. Check authentication and cross-user isolation for access changes, API contracts against clients, migration and rollback on disposable PostgreSQL for schema work, and browser behaviour across themes and widths for UI changes. Use [manual checks](../manual_tests/) where relevant. Never use live user records for tests.
- For an authorised release record branch, SHA, CI and deployment links, migration result, health and outstanding [production checklist](../DEPLOYMENT.md#14-production-checklist) items. A successful health check covers only its reported scope.
