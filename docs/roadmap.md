# MarketMetrics roadmap

Roadmap Organisation owns this single feature register. Check the [decisions](decisions.md), [workflow](feature-development-workflow.md) and [verification records](verification.md) before changing status. The [project log](../PROJECTLOG.md) is historical. Existing [future improvements](../README.md#future-improvements) retain their order and remain proposals. No feature is queued for implementation by this setup.

## Current register

| Change and evidence | Lead and dependencies | Implementation | Verification | Git publication | Deployment | Owner acceptance | Next action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Backend integrity and performance baseline, [V-01](verification.md#v-01-production-baseline) | Historical delivery, lead unrecorded. Requires migrations and production configuration. | Present at `05684e8` | CI passed, independent review unrecorded | Pushed to main | OVH run passed | Unrecorded | Use as baseline. Seek evidence before recording acceptance. |
| [MM-01 — Cache eviction latency](#mm-01-cache-eviction-latency) | Feature Implementation | Complete | [Independent review complete, V-02](verification.md#v-02-mm-01-cache-eviction) | [Pushed to main](https://github.com/bamswag/MarketMetrics/commit/b7586ebc532327dc736bae07eedc747f7135b22a) | [OVH deployment and health passed](https://github.com/bamswag/MarketMetrics/actions/runs/51972418342) | Accepted | Follow-up investigations await approval. |
| [MM-02 — Account email latency](#mm-02-account-email-latency) | Feature Implementation | Complete | [Independent review complete, V-03](verification.md#v-03-mm-02-account-email-latency) | [Pushed to main](https://github.com/bamswag/MarketMetrics/commit/de4cd4914e64e251201ea4818c7cf4f7021e1a7c) | [Validation passed, deploy skipped](https://github.com/bamswag/MarketMetrics/actions/runs/51978652819) | Unrecorded | Reconcile owner acceptance separately. |
| [MM-03 — Fuzzy search latency](#mm-03-fuzzy-search-latency) | Feature Implementation | Complete | [V-04](verification.md#v-04-mm-03-fuzzy-search-latency) | Local main and origin/main at `badbc39` | Manual dispatch requires separate approval | Accepted | Reconcile CI receipt. |
| [MM-04 — Mobile redesign](#mm-04-mobile-redesign) | Feature Implementation, then Testing | Complete | [Independent recheck complete, V-05](verification.md#v-05-mm-04-mobile-redesign) | [Pushed to main](https://github.com/bamswag/MarketMetrics/commit/3addc2bb644b7a6ecf40d2a4f98cd065cc5c1dd5) | [OVH deployment passed](https://github.com/bamswag/MarketMetrics/actions/runs/52140984139) | Accepted | Release verified. |
| [MM-05 — Guest simulations and forecasts](#mm-05-guest-simulations-and-forecasts) | Feature Implementation after MM-04 | Complete | [Independent review complete, V-06](verification.md#v-06-mm-05-guest-simulations-and-forecasts) | [Pushed to main](https://github.com/bamswag/MarketMetrics/commit/5a5445202e095a367ce90fb4ce482aac9c46271c) | Skipped | Pending | Record explicit acceptance separately. |
| [MM-06 — Signed-in calculation errors](#mm-06-signed-in-calculation-errors) | Feature Implementation | Complete | [V-07](verification.md#v-07-mm-06-signed-in-calculation-errors) | [Pushed to main](https://github.com/bamswag/MarketMetrics/commit/5b728eef03dc28125ad39a4177202c938661bb7f) | [Live on OVH with V-09](https://github.com/bamswag/MarketMetrics/actions/runs/52180904952) | Accepted | Release verified. |
| [MM-06-F1 — Forecast timing](#mm-06-signed-in-calculation-errors) | Feature Implementation | Worker complete at `6dae875` | [V-09 worker review](verification.md#v-09-mm-06-f1-forecast-worker) · [Diagnostic trace](https://github.com/bamswag/MarketMetrics/actions/runs/52173643044/job/161334347422) | [V-09 pushed](https://github.com/bamswag/MarketMetrics/commit/c258eeda7a14e0eccee2e0ca4bf6095546674430) | [Push CI passed](https://github.com/bamswag/MarketMetrics/actions/runs/52180570137) · [OVH deployment and health passed](https://github.com/bamswag/MarketMetrics/actions/runs/52180904952) | V-09 accepted | Release verified. |
| [MM-07 — Mobile readability](#mm-07-mobile-readability) | Feature Implementation, then Testing | Complete | [V-10 independent review complete](verification.md#v-10-mm-07-mobile-readability) | [Pushed to main](https://github.com/bamswag/MarketMetrics/commit/bc435d0d3d381b5782a406f50eed2bc68246c85d) | [OVH deployment passed](https://github.com/bamswag/MarketMetrics/actions/runs/52187816070) | Accepted | Release verified. |
| [MM-08 — Safe backend errors](#mm-08-safe-backend-errors) | Feature Implementation, then Testing | Complete at `bc435d0` | [V-11 independent review complete](verification.md#v-11-mm-08-safe-backend-errors) | Commit `8c40dae` | [Push CI passed, OVH skipped](https://github.com/bamswag/MarketMetrics/actions/runs/52649551988) | Accepted | Await release authority. |
| [MM-08-F1 — Caddy access logs](#mm-08-safe-backend-errors) | Feature Implementation, then Testing | Complete at `bc435d0` | [V-12 independent review](verification.md#v-12-mm-08-f1-caddy-access-logs) | Commit `24ec71a` | [Push CI passed, OVH skipped](https://github.com/bamswag/MarketMetrics/actions/runs/52649551988) | Accepted | Await release authority. Reload or recreate Caddy and verify active rules at release. |

| [MM-09 — Chart readiness recovery](#mm-09-chart-readiness-recovery) | Feature Implementation, then Testing | Complete at `bc435d0` | [V-13 independent review](verification.md#v-13-mm-09-chart-readiness-recovery) | Commit `538325e` | [Push CI passed, OVH skipped](https://github.com/bamswag/MarketMetrics/actions/runs/52649551988) | Accepted | Await release authority. |

| [MM-01-F2 — Duplicate history requests](#mm-01-follow-up-issues) | Feature Implementation, then Testing | Complete at `bc435d0` | [V-14 independent review](verification.md#v-14-mm-01-f2-duplicate-history-requests) | Commit `73439b2` | [Push CI passed, OVH skipped](https://github.com/bamswag/MarketMetrics/actions/runs/52649551988) | Accepted | Await release authority. |

| [MM-10 — Instrument history downloads](#mm-10-instrument-history-downloads) | Feature Implementation, then Testing | Complete at `73439b2` | [V-15 independent review](verification.md#v-15-mm-10-instrument-history-downloads) | Commit and push authorised | Pending authority | Accepted | Await push CI. |

| [MM-11 — Browser regression tests](#mm-11-browser-regression-tests) | Feature Implementation, then Testing | Browser suite, frontend CI and guides complete at `73439b2` | Independent checks passed locally | Commit and push authorised | Pending authority | Accepted | Await push CI. |
| [MM-12 — PostgreSQL integration tests](#mm-12-postgresql-integration-tests) | Feature Implementation, then Testing | Approved, queued after MM-11 | Pending | Local work | Pending authority | Pending | Start after browser review. |

Add a row per authorised feature with ID, brief link, lead, dependencies, revision, evidence, blockers and next owner. Keep each state independent. Record the owner approval reference and verified candidate before marking accepted.

## Owner priority

The owner requested MM-04, MM-05 and MM-06 in that order ahead of remaining audit work. Run one feature at a time. The owner explicitly requested MM-06 next after MM-05 verification and publication. MM-05 acceptance remains separate. Publication and deployment require separate authority.

## MM-11 Browser regression tests

Owner approved independent review, expanded browser and frontend CI, and documentation corrections. Testing reviews the original five files first. Feature Implementation owns a separate validation-only frontend workflow for pull requests and main pushes, including locked installation, frontend tests, build, browser checks and lint reporting against the existing baseline. Verify the workflow independently and record local versus hosted evidence. Documentation owns the guides, AGENTS.md, workflow, decisions and verification records. Check guest access, forecast worker, test instructions, links and publication differences. Roadmap Organisation owns this file. Keep MM-10 separate. No publication or deployment authorised.

Owner authorised browser tests first in GitHub. At `73439b2`, add repeatable browser checks for guest and signed-in UI flows, mobile layouts, keyboard navigation, focus and dialogs. Cover instrument navigation, forecast and projection recovery, temporary guest results and signed-in history isolation with disposable fixtures. Check narrow and desktop widths, both themes, text collisions and console errors. Document execution and report gaps. Keep MM-10's four files and two regression tests separate. Require independent Testing of the exact candidate before acceptance.

## MM-12 PostgreSQL integration tests

Owner authorised disposable PostgreSQL tests second. Use the [Compose version](../docker-compose.yml) in an isolated database with synthetic data. Check migration to head, upgrade from previous revisions, downgrade and re-upgrade, transactional rollback, ownership cascades and concurrent registration, watchlist and alert writes. Verify constraints, surviving rows and audit records in fresh sessions. Record cleanup and repeatable commands. Require a separate candidate and independent review. Both test briefs exclude production, publication and deployment.

## Proposed testing and documentation work

Pending separate approval. Add Caddy log redaction regressions and coverage reporting. Propose a licence, contribution guide and security reporting policy for owner review.

## MM-10 Instrument history downloads

Owner approved audit #10 in Roadmap Organisation. The [instrument service](../app/services/instruments.py) fetches complete bars before choosing the effective range. Measure cold and warm latency, provider calls, rows and bytes across all requests, including readiness and earliest-date lookups. Compare the baseline with selected-window fetching and reuse of verified metadata. Preserve all response fields, exact history counts, range eligibility and fallback, MAX, OHLC, sampling, extrema, percentage change and MM-09 recovery. Check short, sparse, flat and long histories, equities, ETFs and crypto, date boundaries, cache expiry, concurrent requests and provider failures. Retain full history where needed for correctness. Use disposable fixtures, run backend tests and diff checks, and submit the exact candidate to independent Testing. Preserve existing edits. Acceptance, publication and deployment require separate approval.

## MM-09 Chart readiness recovery

Feature Implementation relayed owner approval for audit #9. Prevent [readiness checks](../app/services/chart_readiness.py) from caching failed batches or omitted symbols as insufficient history. Verify immediate recovery, mixed results, genuine negative caching, eligibility and cache bounds. Check search, watchlists, recommendations and the separate [movers fallback](../app/services/market_overview.py). Preserve V-11 and Caddy edits. Isolate the review by file and require independent Testing before acceptance.

## MM-08 Safe backend errors

**MM-08-F1 — Caddy access logs.** The owner approved configuration changes and independent disposable proxy tests in Roadmap Organisation. The [proxy configuration](../Caddyfile) writes access logs to stdout without explicit URI filtering. Protect password reset and verification paths, OAuth callback queries and sensitive headers including referrers and redirects. Preserve routing and useful safe diagnostics. Validate with the Compose Caddy version, inspect synthetic success and failure logs, and verify upstream requests remain intact. Preserve V-11 and existing edits. Production logs remain unexamined. Acceptance and release require separate approval.

Owner approved audit finding #13 across the backend in Roadmap Organisation. Trace [routes](../app/api/routes/), services, integrations, [global handlers](../app/main.py), validation, redirects, WebSocket messages and close reasons, and application and server logging. The movers routes return raw exception text. Quote stream errors can expose exception text to browsers and logs. Identify existing safe user-facing messages and client dependencies before changing mappings.

Use stable, actionable errors for expected failures and generic messages for unexpected ones. Retain safe diagnostic context without raw exceptions, sensitive paths, credentials, personal data, provider bodies or SQL. Preserve status codes, response shapes, authentication, cleanup and retry semantics. Check forecast and projection 429 with Retry-After of two seconds, [client recovery](../frontend/src/lib/api.ts), quote backoff, recovery and fatal or exhausted close behaviour. Keep the scope to error handling. Escalate changes to public contracts or deployment settings.

Use disposable fixtures with synthetic markers in exception text, validation inputs, URLs and nested causes. Verify response bodies, headers, redirects, frames, close reasons and captured logs, including framework handling. Run focused regressions, backend suite, relevant client tests and diff checks. Require independent Testing of the exact candidate and report any unverified paths. Acceptance, publication and deployment require separate approval.

## MM-07 Mobile readability

Owner authorised a mobile layout pass across every page in Roadmap Organisation. Start with the crowded Top 3 gainers and Bottom 3 losers on landing and dashboard. The [shared section](../frontend/src/components/DailyMoversSection.tsx) stacks panels on phones but [each card](../frontend/src/components/DailyMoverCard.tsx) also has category columns. Inspect rendered content and the dedicated movers pages. Give each category adequate width, stack or reflow cards at narrow sizes, align prices and signed changes, and allow long names and symbols to wrap. Preserve readable type, touch targets, brand, both themes and desktop behaviour.

Audit every [route](../frontend/src/app/AppRouter.tsx) and shared overlay, including authenticated and administrator screens, loading, empty and error states. Fix actual text collisions, clipping and crowded controls. Use populated fixtures with long names, large values, emails, labels and validation messages. Check both themes at 320, 360, 390 and 430 px, intermediate breakpoints, landscape and enlarged text. Verify chart labels, tooltips, menus, tables, forms and dialogs, keyboard focus and page overflow. Capture before and after screenshots and a route matrix. Run frontend tests, build, lint against baseline and diff checks. Require independent review of the exact candidate and explicit acceptance before any publication or deployment.

## MM-04 Mobile redesign

Redesign mobile web across every [router entry](../frontend/src/app/AppRouter.tsx), including public, account, admin, authentication and token routes, legal pages, guides, search, movers, dashboard, watchlists, alerts, history, instruments, forecasts and projections. Use existing brand and themes. Inspect current mobile layouts and use frontend design, accessibility and browser testing skills. Treat home screen as a phone viewport with immediate access to the page title and primary action. Allow natural vertical scrolling for long content.

Use consistent mobile navigation and page layouts, readable charts and forms, accessible touch targets, safe-area spacing and usable tables, menus and dialogs. Check loading, empty, error and populated states. Preserve desktop layouts, functionality, permissions and calculations. Verify each route in both themes at 320, 390 and 430 px, with tablet and desktop checks, rotation, keyboard, focus and reduced motion. Check overflow, obscured controls, clipping and console errors. Capture representative screenshots and a route matrix. Run frontend tests, build, diff check and lint against the current baseline.

## MM-05 Guest simulations and forecasts

Owner authorised start after GitHub confirmed the MM-04 push. Make guest runs accessible from instrument pages and direct links, with clear feedback that guest results are temporary. Test reload, sign-in after a run and account switching. Preserve existing signed-in projection saves and prevent invalid credentials or database failures from silently becoming guest sessions. Use disposable data, check mobile and desktop, and request independent review of the exact candidate. MM-06 remains separate.

Enable guest runs through UI and API. The [forecast endpoint](../app/api/routes/forecasts.py) accepts public requests while the [client](../frontend/src/lib/api.ts) requires a token. [Simulation execution](../app/api/routes/simulations.py) requires authentication. Trace growth projection and history paths separately. Guests must have zero saved simulation or forecast history, including browser storage or later account attachment. Preserve signed-in behaviour and protected history operations. Verify guest and signed-in runs, invalid sessions, account isolation and provider limits. Keep calculations and capacity controls.

## MM-06 Signed-in calculation errors

**MM-06-F1 worker approval.** Owner approved one lazy spawned forecast worker for model loading and inference at `6dae875`. Keep market I/O and capacity in the API process, with process-local model caching, bounded execution, graceful shutdown and recovery. Send only required market and model inputs. Preserve the strict heartbeat check, results, guest privacy and history rules. Testing must verify normal suite order, staged GC, cold and warm costs, memory with representative models, parity, concurrency, cancellation and recovery. Check OVH host and container headroom against measured peak before release. Separate acceptance and release approval required.

**MM-06-F1 — Forecast timing failures.** Owner authorised Feature Implementation and independent Testing at `5b728ee`. The event-loop heartbeat exceeded the strict 100 ms limit on two push attempts and two manual validation attempts. See V-07. Compare cold and warm model loading, inference, thread scheduling and runner load separately. Distinguish a real stall from timing noise using repeated matched runs and a deliberately blocking control. Preserve the responsiveness requirement, forecast results, capacity and privacy. Fix the demonstrated cause, run the full backend suite and submit the exact candidate and evidence to Testing. Require independent verification and owner acceptance before publication and manual OVH release.

Owner authorised start in Roadmap Organisation with “lets get to mm06”. Check forecast and projection auto-runs, rapid changes, cancellation, capacity recovery, expired sessions, missing model or history, and signed-in history writes. Exercise the standalone simulation endpoint separately. Compare guest and signed-in results under identical fixtures. Preserve calculations, account isolation, guest privacy and capacity limits. Distinguish expected errors from defects. The CI timing failure below is a lead only. Report unresolved cases and request independent Testing of the exact diff.

Reproduce reported forecast and simulation failures with disposable accounts and safe fixtures. Collect symbol, inputs, time, error text and environment. Trace client requests, session handling, provider data, model availability and capacity limits. Fix confirmed causes and add regression tests. Check signed-in and guest flows. Root cause pending.

## MM-03 Fuzzy search latency

Owner authorised work in Roadmap Organisation with “lets get to solving this now” on fuzzy matching. Reduce CPU time for misspellings and ambiguous queries in [catalogue scoring](../app/services/search.py) and check responsiveness of [company search](../app/api/routes/search.py). The async route scores candidates synchronously before checking chart readiness. Measure scoring separately from provider work.

Compare median and p95 latency, CPU and memory on the current catalogue and a deterministic larger fixture. Include cold and warm searches, concurrent requests, short, exact, prefix, alias, typo, ambiguous, long and unmatched queries. Measure unrelated request responsiveness with mocked readiness. Evaluate skipping comparisons where length difference exceeds the allowed edit distance and stopping once the best possible score is known. Choose the smallest measured improvement.

Compare ordered results and scores against the baseline for equities, ETFs and crypto pairs, including ties, punctuation, case, whitespace, inactive entries and catalogue refresh. Preserve thresholds, existing ranking, the 75-candidate limit, readiness filtering and the 50-result cap. Keep the API, provider behaviour and catalogue data intact. Exclude new dependencies, unrelated changes, publication and deployment. Run focused parity tests, backend suite and diff checks. Hand the exact candidate and measurements to Testing for independent verification.

## MM-02 Account email latency

Owner authorised implementation in Roadmap Organisation with “lets get to solving this now” on the registration and password reset finding. [Auth routes](../app/api/routes/auth.py) wait for [Brevo delivery](../app/services/email.py) after [account or token persistence](../app/services/auth.py). Each send creates a client. Shorten the response wait for signup and forgot-password while retaining reliable delivery attempts.

Measure median and p95 response time separately from delivery completion with deterministic slow, successful and failed provider fixtures. Compare cold and warm connections and concurrent requests. Evaluate post-response delivery and a reusable, safely closed HTTP client. Keep work bounded and report shutdown, overload and restart risks. Escalate any durability trade-off or need for an outbox, migration or external queue before adopting it.

Preserve status codes, generic reset responses, token security and expiry, and one delivery attempt after successful commit only. Unknown accounts and failed writes must send nothing. Keep database sessions out of deferred work. Protect secrets and personal data. Check timeout, rejection, duplicate registration, concurrent requests, client cleanup and shared admin, alert and email-change callers. Exclude unrelated changes, live email, publication and deployment. Run focused and backend tests and diff checks. Send the exact candidate and evidence to Testing for independent review before acceptance.

## MM-01 Cache eviction latency

Owner approval in Roadmap Organisation: “lets get feature implementation to solve this problem then” referring to price history and movers. Reduce pauses during expiration and capacity trimming in [price history](../app/services/price_history.py) and [market overview](../app/services/market_overview.py). Five cleanup paths force garbage collection after eviction and sort entries on overflow. The impact is unmeasured.

Measure representative expiry, overflow and warm hits with repeatable local fixtures. Compare latency (median and p95) and memory across repeated cycles before and after the smallest justified change. Check forced collection first. Preserve expiry, capacity, eviction order, lock safety, provider calls and returned data. Exclude other caches, API changes, dependencies and publication. Escalate any memory or concurrency trade-off.

Require focused regression checks, relevant backend tests, a clean diff check and independent Testing of the exact diff. Report results, limitations and any inconclusive measurements before requesting owner acceptance.

Owner accepted the [V-02 candidate](verification.md#v-02-mm-01-cache-eviction) in Roadmap Organisation with “i approve MM-01” and authorised GitHub to commit and push the fix to main.

## MM-01 follow-up issues

MM-01-F1 remains open for investigation. MM-01-F2 has implementation approval.

- **MM-01-F1 — Long-run memory retention.** Close-history expiry retained 123.88 KiB after 40 cycles versus 6.48 KiB on the baseline. Most of the increase appeared by cycle 10. Repeat longer runs with representative payloads and track retained allocations and process memory to distinguish a plateau from sustained growth.
- **MM-01-F2 — Duplicate provider requests during eviction.** Owner approved implementation in Roadmap Organisation. Feature Implementation leads at `bc435d0`, with independent Testing. Eviction can remove the lock for an active close-history refresh, allowing a second provider call. Reproduce overlapping expiry and overflow for closes, bars and earliest dates. Keep a single lock per active key through the last waiter. Verify one provider call for overlapping successful requests, independent keys, cancellation, failure recovery and bounded idle lock storage. Preserve cache policy and return values. Isolate the candidate from MM-08, MM-08-F1 and MM-09. Require exact diff, focused regressions, backend suite and independent review before acceptance. Publication and deployment require separate authority.

## Handoff receipts

Owner accepted MM-10, MM-11 including frontend CI and documentation corrections. GitHub authorised to commit and push to main. Await both validation results.

MM-11 independent review in Testing turn `01a2c6d3-c9c4-7d22-815d-18501199d588` recommends acceptance. Workflow SHA-256 `7d4ceb2b7a4a58238dd14e61b09ab3d0d4c5813172a2c80478ad68b63448f65c`, seven documentation hashes and 64 links verified. Local lint gate passed at baseline and rejected simulated regressions. Feature Implementation passed a clean locked install. Hosted Ubuntu CI and Chromium installation remain unverified. Owner acceptance pending.

MM-11 Testing turn `01a2c6d0-3c52-7640-b1bc-015843617e8d` matched five files and patch SHA-256 `ee74a5baf4c4561a498cfdd03f62fbc413fc17a94fafabd7802847ef2b6599f2`. Seven browser tests, 14 frontend unit tests, TypeScript and build passed. Lint baseline 29 errors and 13 warnings. Mocked Chrome at 320 and 1440 in both themes. Native devices, other browsers and database isolation unverified. CI and documentation work acknowledged in turns `01a2c6d0-5c7b-7ad1-b2ea-ba78a11f98fe` and `01a2c6d0-7aaf-75b1-bea2-f785516d8cba`.

Roadmap Organisation sent the AGENTS.md rule requiring Superpowers and Ponytail on every task to all five other chats. All five acknowledged.

GitHub reported [push validation](https://github.com/bamswag/MarketMetrics/actions/runs/52649551988) at `73439b2` for MM-08, MM-08-F1, MM-09 and MM-01-F2. 181 backend tests, two frontend test files and build passed. OVH skipped. MM-10 independently passed in Testing turn `01a2c6a0-b254-7572-a9c6-863b76bb79c6`. See V-15.

Roadmap Organisation matched the MM-10 four-file diff SHA-256 `be3f648f33292f6ad4dca45724baad41902d8271a71cda3c1a3b8ca005b7374d` and relayed the review to Testing in turn `01a2c6a0-b254-7572-a9c6-863b76bb79c6`. Feature Implementation reports 183 tests and 193 comparisons passed. Warm 1M service time fell from 2.15 to 0.19 ms with no provider calls on either version. Cold requests still fetch full history to preserve exact counts. Independent review pending.

Feature Implementation acknowledged MM-10 in turn `01a2c472-23be-7b61-9141-99cb0be14c10`. Testing start sent in turn `01a2c472-3786-7eb2-9d52-dd458b3a429e`. Await exact candidate.

Feature Implementation relayed explicit owner acceptance of V-11 through V-14 and the commit and push request in GitHub turn `01a2c46d-ea91-79e1-a153-81f942792e9c`. GitHub matched all six fingerprints. Local main and origin/main point to `73439b2`. Await GitHub CI confirmation. Deployment requires separate approval.

Testing reproduced duplicate calls in all six MM-01-F2 baseline cases and confirmed one call per case on the exact candidate. Roadmap Organisation matched the two-file diff to V-14. Testing recommends acceptance.

MM-01-F2 start acknowledged by Feature Implementation in turn `01a2c246-71fd-7cd0-94c3-5f5b9d2f3eef` and Testing in turn `01a2c246-86a7-7152-baa7-31ccfe447bd0`. Both will reproduce the duplicate request. Independent review awaits the exact candidate.

Testing confirmed MM-08-F1 and MM-09 and recommended acceptance alongside MM-08. Roadmap Organisation matched all five fingerprints for V-11 through V-13, excluding the four MM-09 files from the V-11 tracked diff. Acceptance and release pending.

Testing received MM-09 in turn `01a2c235-8962-72e0-bebf-ea55ef6c6e5a`. Roadmap Organisation matched `git diff -- app/services/chart_readiness.py app/services/market_overview.py tests/test_chart_readiness.py tests/test_movers.py` SHA-256 `82d5ed310bdbbfc8d82b7444cba805d6edd03a4b698055d72fc075518bb0747b`. Feature Implementation reports 178 combined backend tests and 42 focused tests passed in both combined and isolated checks. Failed or omitted history stays unverified without negative caching. Explicitly insufficient history retains its TTL. Daily and featured movers skip caching after failed history fallbacks. Persistent outages may increase provider calls. Live behaviour remains unverified.

Testing acknowledged MM-09 in turn `01a2c231-ebbb-79a2-b6f2-ce2ce8f1ca19`. At start, V-11 fingerprints matched and the separate Caddyfile diff SHA-256 was `b8a21ebea2fb54f68637859b2ce93bc880df83015c5f89f6ec9eaa66d0a2e7ed`. Track Caddy verification separately.

MM-08-F1 implementation requested in turn `01a2c212-8ba9-7360-ab3f-277d05843a81`. Testing acknowledged in turn `01a2c212-a1ee-7f13-b134-dce41dc62b15` and confirmed V-11 hashes. Verify Compose image compatibility and include a Caddy reload or recreation and active configuration check in the release plan.

Testing completed MM-08 review in turn `01a2be41-f331-74d0-a20c-49a25b6a5d7a` and recommended acceptance. Roadmap Organisation matched all three hashes again. See V-11.

Testing acknowledged MM-08 review in turn `01a2be41-f331-74d0-a20c-49a25b6a5d7a`. Roadmap Organisation matched base `bc435d0d3d381b5782a406f50eed2bc68246c85d`, 23 tracked files via `git diff -- app tests` SHA-256 `37bf4f7c5bbe36307d8f73f137cdc4d3d5bc579d887f51d1cc3856b33fddb43c`, and untracked `app/core/errors.py` SHA-256 `caea8a84e74ca9ec9066abfd958524a34897c25cd7ecc1d9d8c1dcfab457ed8a` and `tests/test_safe_errors.py` SHA-256 `712f5c9e9d97ede8d11d04968fdf8f3670433ae60050d3098023165554009da9`. Diff check passed. Feature Implementation reported 176 backend tests including eight focused cases and 14 frontend tests passed. Testing confirmed the frontend result and is checking Uvicorn logs.

Feature Implementation acknowledged MM-08 in turn `01a2bcde-62b0-7613-a2ca-62f39d741196`. Roadmap Organisation sent the independent verification brief to Testing in turn `01a2bcde-89e8-7322-a8ff-dd8600b54b0a`. Await exact candidate.

The owner explicitly accepted MM-07 and authorised release in GitHub turn `01a2b9cf-82f9-7672-acb4-3c23f72a34fa`. Roadmap Organisation matched the published diff to V-10 and confirmed both workflow results. GitHub reported HTTP 200 with the database healthy.

Testing completed MM-07 review in turn `01a2b9c9-5255-7d33-be10-8b58bf57be43`. Roadmap Organisation matched the candidate again. GitHub acknowledged the owner's release request in turn `01a2b9ce-c7c2-74f3-a53e-d640ff3ced8f` and confirmed the hold pending acceptance.

Testing received MM-07 in turn `01a2b9c9-5255-7d33-be10-8b58bf57be43`. Roadmap Organisation matched base `c258eeda7a14e0eccee2e0ca4bf6095546674430` and the 15-file `git diff -- frontend/src` SHA-256 `bd88d9021727892dcd004ee8974cbd7fd4ae15a68e131c64774338c4dfdc3400`. Diff check passed. Testing reported 14 tests, TypeScript and build passed. Lint matched 29 errors and 13 warnings.

Feature Implementation reported 700 checks across 25 route cases and two themes, plus 33 desktop and 33 state checks, with no flagged collisions, clipping or page overflow. See `/tmp/mm07.PLqNfYXg/reflow-matrix.md` for screenshots. The revision stacks phone categories and addresses desktop badge collisions and chart clearance. Chrome emulation used synthetic fixtures. Native devices, browser zoom, live data and exhaustive overlays remain unverified.

Feature Implementation acknowledged MM-07 in turn `01a2b9ab-94bf-7070-94be-9b5636e4c898`. Testing acknowledged the start request in turn `01a2b9ab-b9e0-7201-bf67-40a7491ab549`.

GitHub confirmed MM-06 and MM-06-F1 release in turn `01a2b998-749f-7a02-bb6c-285238cdf463`. Roadmap Organisation verified the published revision and successful deployment job. Documentation handoff sent.

Testing completed the worker review in turn `01a2b98d-1107-7ef3-b247-afb27999159b` and recommended acceptance. Roadmap Organisation matched all three hashes and confirmed the active OVH model matches the tested artifact by SHA-256. Available host memory was 2,901 MiB against 307.2 MiB combined local peak readings. See V-09.

MM-06-F1 worker review acknowledged by Testing in turn `01a2b98d-1107-7ef3-b247-afb27999159b`. Roadmap Organisation matched base `6dae875`, tracked diff for app/api/routes/forecasts.py, app/forecasting/training.py, app/main.py and tests/test_forecasting.py SHA-256 `7e41b67c8c1948aae50034c56e676f61ed2ad681fa266ed39deb2628976bbe3d`, untracked app/forecasting/worker.py SHA-256 `794bcdcb5b8870f71d3f32d101e77e8df60a6bde33fb580ae18e3fc24bb7e170` and new-file diff SHA-256 `31c9920596e6213fb6a056871a3996a880df92acafd9b672b70f6e88849e01e1`. Diff check passed.

Feature Implementation reports 168 tests passed, 24/24 exact fixture responses per run, staged worker collections of 117–122 ms with API gaps of 5.72–29.87 ms and concurrent suite maximum 88.67 ms. Cold RF time rose from 487 to 1,706 ms. Separate API and worker peaks total 308.2 MiB versus 220.5 MiB baseline. This fits the 2,892 MiB OVH snapshot with substantial margin. Testing was asked to check the actual tracked model, which matches a deployed artifact by size (6,025,489 bytes). Actual model peak, Linux CI and live traffic remain unverified.

Feature Implementation acknowledged worker approval in turn `01a2b988-2612-7f41-8ac0-9bd35ca16ff0` and Testing in turn `01a2b988-4354-7582-9402-ff112b383da6`. OVH read-only snapshot showed 2,892 MiB available of 3,814 MiB, zero swap in use, no separate app memory cap, app cgroup current 137 MiB and peak 156 MiB, zero OOM events. Deployed prediction artifacts occupy 18 MiB. Compare representative worker and API peak usage with available memory before release.

MM-06-F1 architecture decision pending. In three staged 90-day Random Forest runs, thread heartbeat gaps reached 113.85–118.76 ms. A spawned worker kept parent gaps at 5.69–5.72 ms despite 109–113 ms worker collections. Recursive results matched. Clearing the fixture model removed 328 of 289,447 tracked objects. Cold model load measured 790 ms in a thread versus 1,175 ms with spawn. Separate peak RSS readings were 209 MiB single process versus 93 MiB parent and 206 MiB child with a small model. Shared pages can overlap. Production memory headroom remains unverified. Await owner decision on a single lazy worker for model load and inference before implementation.

Feature Implementation confirmed owner approval to implement the GC pause fix at `6dae875`. Testing acknowledged start in turn `01a2b980-7126-72c3-b8b6-15c31d1d4465`. After full collection, 86 preceding tests left 289,456 tracked objects locally versus 197,519 in isolation. The 11 preceding forecast tests alone left 256,252. Two of four normal-order CI runs had full collections near 81 ms, versus zero of four heartbeat-first runs. This shows a larger retained heap. The specific trigger remains open. Require normal suite order, strict timing, pressure, memory, parity, capacity, concurrency and privacy checks.

MM-06-F1 prevention probes at `6dae875` reproduced the pause in three deliberately staged trials with 3.2 million retained lists. Heartbeat gaps of 129–139 ms overlapped worker collections of 122–135 ms. Snapshot reuse still failed all three. Precollection moved the delay earlier. Raising thresholds, freezing or disabling GC affects the interpreter. In a separate cycle workload, peak allocations rose from 525 KiB to 4,764 KiB at 10× threshold and 10,092 KiB with GC disabled. Parent-process isolation kept its heartbeat within 7.25 ms while the child still failed. This was a control, with no integrated solution. Fixture responses matched.

Testing acknowledged the retention and suite-order investigation in turn `01a2b96c-5e6b-77a0-a76d-9cf807545d53`. Compare retained object types and owners before the forecast test in matched full suites. Synthetic pressure establishes a mechanism, while the exact CI trigger remains open.

Testing reported [diagnostic run 52173643044](https://github.com/bamswag/MarketMetrics/actions/runs/52173643044) on `diagnostics/mm06-heartbeat` at `83cc3c9d95e3f4c9fcca6627dd4a5a0acc93ac58` based on `6dae875`. Job 2 failed at 140.54 ms. Generation-2 garbage collection during benchmark feature construction on the inference worker lasted 140.70 ms, with 140.35 ms worker GC CPU, 0.68 ms event-loop CPU and zero recorded event-loop run-queue wait. This identifies the immediate cause in job 2. Job 1 passed with 94.08 ms GC, jobs 3 and 4 passed without comparable collection, and all 48 isolated runs passed with a maximum traced gap of 20.41 ms.

Feature Implementation acknowledged the trace in turn `01a2b968-38b4-7cc2-98b3-5c5da879af36` and is comparing prevention options with disposable fixtures. The allocation trigger and cause of the earlier 143.43 ms failure remain unknown. Require the original strict limit, full-suite evidence, memory and forecast parity checks. Owner scope is investigation only.

GitHub investigation turn `01a2b902-7e07-7922-8494-2c9ba615e7d5` confirmed matching runner image, Python, cache keys and installed packages. The passing suite took 30.929 s and the failing suite 26.904 s. Neither run captured phase traces. Testing turn `01a2b902-6c0d-77c2-98ef-f371902cd468` independently confirmed the local results. Next decision is whether to authorise diagnostics on a temporary branch without a deploy job.

MM-06-F1 recurrence at `6dae875`. Feature Implementation and Testing each passed 166 tests twice in fresh local processes. Testing measured 9.10 ms idle and 11.29 ms under load in full suites, with a peak of 27.88 ms across twelve loaded isolated runs. Feature Implementation measured 8.62 and 9.50 ms in fresh suites. Both detected deliberate blocking above 100 ms. The local macOS arm64 Python 3.12.10 environment differs from Ubuntu x64 Python 3.12.16 in CI. The 143.43 ms gap remains unexplained. Recommend a separately authorised runner trace of heartbeat, worker phases, CPU, garbage collection and scheduling pressure before another release attempt.

Testing acknowledged the recurrence in turn `01a2b8f2-3a14-7af1-a496-a547a969f5f3` and is comparing full-suite, isolated and loaded timing. Documentation acknowledged in turn `01a2b8f2-4530-7ac3-bce1-a3094a5a4e0d`. Feature Implementation received the request in turn `01a2b8f2-2bb1-7c90-8c22-e5ffc45bea6b` and requested direct messaging permission. Investigation findings pending.

GitHub confirmed publication of MM-06-F1. Roadmap Organisation matched the committed diff to V-08. Push CI passed on the first attempt. Manual validation failed at 143.43 ms against the strict 100 ms limit. GitHub contacted Feature Implementation and Testing for diagnosis and Documentation for the release record. No further release authority.

Feature Implementation relayed owner acceptance of V-08 and authority to commit, push and deploy MM-06 to OVH after CI passes. Roadmap Organisation matched the accepted diff. GitHub acknowledged the request in turn `01a2b8c6-7d91-75f0-aa8c-4df8f6c0d9eb`.

Testing completed MM-06-F1 review and recommended acceptance. Roadmap Organisation matched the exact diff again. See V-08 for local results and the unresolved CI gap.

Testing received MM-06-F1 in turn `01a2b8bd-2442-7950-8b2a-9d90fc699a9a`. Roadmap Organisation verified base `5b728ee` and `git diff -- app/forecasting/training.py tests/test_forecasting.py` SHA-256 `47d89675b0335a458022e47e2fc5ccd4ed4b18461b0b85f83bc7be17a21a770a`. Diff check passed. The candidate builds an ordered float64 row without per-column type inference. The strict 100 ms assertion remains.

Feature Implementation reports 166 backend tests passed. In 32 matched Python 3.12.10 macOS runs, median and maximum heartbeat gaps fell from 49.0/52.6 to 12.2/13.4 ms. The blocking control failed on both versions and model predictions matched. One first-install import stalled for 955 ms. The ordinary CI failure was not reproduced locally. Independent review and owner acceptance pending.

MM-06-F1 investigation underway at `5b728ee`. Feature Implementation reported overlap with inference in an initial Python 3.9 probe. Matched cold and warm Python 3.12 runs with pinned dependencies are pending. Cause remains open.

MM-06-F1 start acknowledged by Feature Implementation in turn `01a2b8b7-3126-7d33-9cca-0642413372bb` and Testing in turn `01a2b8b7-4f7b-7751-98f6-3bb6e969c598`. Independent review awaits the fix candidate.

GitHub relayed explicit owner acceptance, push and OVH authority for MM-06. Roadmap Organisation matched the published four-file candidate to V-07. Deployment validation failed twice. Documentation acknowledged the handoff in turn `01a2b8b5-8514-77e2-9f1f-24c8a3948cd4`.

Testing completed MM-06 review in turn `01a2b89b-40d6-7f12-a2f7-1a14e3657ea3` and recommended acceptance. Roadmap Organisation matched both hashes again. See V-07.

Testing acknowledged MM-06 review in turn `01a2b89b-40d6-7f12-a2f7-1a14e3657ea3`. Roadmap Organisation verified the tracked diff for frontend/src/lib/api.ts, frontend/src/pages/ForecastPage.tsx and frontend/src/pages/GrowthProjectionPage.tsx (SHA-256 `93d576a29caa83814a4f031cae9e96622d11c28099aeba802f426e33c3ca0fcb`) and untracked frontend/src/lib/calculations.test.ts (SHA-256 `584f52ee1f6ce769718cb9d06ed228383ff0d3071592cf80406da58169837103`). Diff check passed.

Feature Implementation reproduced dropped projection edits and overlapping requests returning 429 in signed-in and guest fixtures. The candidate combines edits, cancels stale requests and adds one cancellable 429 retry and manual recovery. Reported build, 165 backend and 14 frontend tests passed. Lint reported 29 errors and 13 warnings against 29 and 14. The timing test passed ten local runs at 52.3–85.8 ms. The CI failure, live provider behaviour and original production reports remain unverified. Browser cancellation may leave server work running.

MM-06 start sent to Feature Implementation in turn `01a2b896-6d80-7f21-9f20-f1c6147ee54f`. Roadmap Organisation relayed the start to Testing in turn `01a2b896-dc5d-70a0-978e-934d8272dff6`. Feature Implementation confirmed start after owner messaging approval. Testing acknowledged the direct handoff and baseline in turn `01a2b897-3e1f-7741-b3f2-a5adcb129029`. UI errors and CI timing are separate investigations.

GitHub confirmed the MM-05 push in turn `01a2b88d-8d19-7711-81a4-a728b0c85514`. Roadmap Organisation matched the published diff to V-06. CI passed on retry after an existing forecast timing check measured 177 ms against 100 ms. OVH deployment was skipped.

Feature Implementation relayed the owner's MM-05 commit and push request. GitHub acknowledged in turn `01a2b88a-fe04-7dd0-93cf-b77c3f517bf2`. The local diff matched V-06. Publication confirmation and explicit acceptance pending.

Testing completed MM-05 review in turn `01a2b886-36d0-7fc3-b377-d2c9f7524aad` and recommended acceptance. Roadmap Organisation matched the local candidate to V-06.

Testing acknowledged MM-05 review in turn `01a2b886-36d0-7fc3-b377-d2c9f7524aad`. Roadmap Organisation matched `git diff -- app frontend/src tests` SHA-256 `46ec0ca9efce5c319bf848d81048bd38acfe2fee05ea0fb76357856e5ffc2013` at base `3addc2b` and checked whitespace. Feature Implementation reports 165 backend and seven frontend tests, build and mocked Chrome checks at 320 and 1280 px passed. Lint matched 29 errors and 14 warnings. Only signed-in projections save. Guest runs, reload, sign-in, history rerun, account switching, storage and 401/429 responses were checked. Live provider and production checks remain unverified.

Feature Implementation confirmed MM-05 start and owner messaging permission. The UI uses long-term projections. Supplied credentials now use required user validation. Testing confirmed the baseline and all three endpoint checks in turn `01a2b880-7748-72f3-897f-1baef83bc8e9`. Await review candidate.

MM-05 start sent to Feature Implementation in turn `01a2b87d-f5dd-7d81-82ce-a110854ca897`. Direct messages from that chat require owner permission there. Roadmap Organisation relayed start to Testing, which acknowledged in turn `01a2b87e-5e82-7be0-bf62-d9b04afc9175`.

Feature Implementation relayed owner acceptance of MM-04 V-05 and initial authority for commit and push only. Both hashes matched the published files. [Push validation passed](https://github.com/bamswag/MarketMetrics/actions/runs/52139735335). The owner separately authorised OVH deployment in GitHub, which reported successful migrations, restart and HTTP 200 with database healthy. Roadmap Organisation confirmed both run results.

MM-04 chart recheck passed for forecast, projection and instrument at 320, 390 and 430 px in both themes. Testing found missing search tooltips at 320 px. Feature Implementation revised the admin dialog and search card. Testing confirmed both fixes in turn `01a2b85e-cdf3-7d23-b1ca-b76e7878b1c6` and recommended acceptance. Roadmap Organisation matched both hashes to V-05.

MM-04 revised chart candidate retains the tracked diff below. Roadmap Organisation matched the new mobile.css SHA-256 `ffb6c58323b78a015c0cdc576826e2525ef6a61183532be2ee8430507873ab0b` and checked whitespace. Feature Implementation reported build and seven tests passed. Testing is reviewing contrast, axes, touch tooltips and statistics in turn `01a2b857-b4db-7652-974a-ba92fca8188e`.

**Original blocker** from the first independent review. At 320 px, Tab moved from Deactivate user to Force logout, Promote and Send verify behind the overlay. Escape left the dialog open. Require focus containment, dismissal and focus restoration on retest. The original 300-row matrix passed page overflow checks. Populated dark charts fitted at 320 px after correcting fixture errors. Original build, TypeScript and seven tests passed. Lint matched the reported baseline.

Testing acknowledged MM-04 review in turn `01a2b851-0e7d-7b11-8fbe-6c120364991f`. Roadmap Organisation matched the tracked diff for frontend/index.html, frontend/src/components/SideNav.tsx, frontend/src/main.tsx and frontend/src/pages/LandingPage.tsx (SHA-256 `f783c8b400c60f28ec9a2f32080a7a6a45ba11e76e55564d173a03bd1d5c037e`) and untracked frontend/src/styles/mobile.css (SHA-256 `b2a262bbf37f1110953b4bf6cdc69e84a87fa39dd31f77913e1aa3447601c719`). Diff check passed.

Feature Implementation reports seven tests and build passed, lint unchanged at 29 errors and 14 warnings. The mocked reduced-motion matrix at `/tmp/mm04-AdyfDqEVlW/final.json` covered 25 routes, two themes and six widths without page overflow or console errors. Home axe and keyboard drawer checks passed. Real devices, live data, populated forecast and projection, alert editing, admin dialogs and exhaustive states remain gaps. Independent review pending.

Feature Implementation acknowledged MM-04 in turn `01a2b849-510f-7f81-b8f6-88a8428824f2` and is inspecting mobile screens with mock data. Reported lint baseline at `badbc39` is 29 errors and 14 warnings. Testing acknowledged the start handoff in turn `01a2b84c-3850-7990-864e-945279d4db7a` and is preparing the review matrix.

Feature Implementation relayed the owner's explicit acceptance of MM-03 and request to commit and push the V-04 candidate. Roadmap Organisation matched the local diff to V-04 again. GitHub publication confirmation pending.

MM-03 acknowledged by Feature Implementation in turn `01a2b35c-3e43-7b43-984b-7cf2bfcc4381`. Testing confirmed the start handoff and base `de4cd49` in turn `01a2b35c-964e-7970-bb02-fa60d7c51b9d` and received the review in turn `01a2b35e-8941-7031-bfb1-9a7a0f7945e6`. Roadmap Organisation verified the search service and tests diff SHA-256 `f7a902c5082a313666245298b32da2a870999a65a99e54e4fd5495e86827e19d` and whitespace.

Feature Implementation reports 161 backend tests and nine focused tests passed, with parity on 458 local and 13 large-fixture queries. Testing completed independent review in the same review turn and recommended acceptance. See V-04.

MM-02 revised candidate matched locally. Testing completed the recheck in turn `01a2b340-c4a8-73d1-8bb2-359e3df93962` and recommended acceptance. See V-03. The timings below apply to the earlier candidate.

Testing acknowledged MM-02 review in turn `01a2b330-c8b4-7730-b62f-30d2033f8356`. Roadmap Organisation matched the diff for app/main.py, app/services/email.py and tests/test_auth.py (SHA-256 `5f775c22ab8a374127a63b23394f6f13a413d212f454ba69a8124bc365b65c11`) and checked whitespace. Feature Implementation reports 159 backend tests and five focused checks passed. With simulated 100 ms provider delay and 25 ms cold cost, registration median/p95 moved from 150.6/155.8 to 111.6/116.6 ms and reset from 152/157.4 to 112.1/115.6 ms. Provider wait remains. Pool saturation may cause timeouts. Production impact unverified.

MM-02 acknowledged by Feature Implementation in turn `01a2b32d-25e8-7263-a2a5-6fc537a78079`. Testing acknowledged start in turn `01a2b32f-5cdf-7052-87c1-5e5de198f2fb`. Feature Implementation chose synchronous delivery with connection reuse after identifying restart loss and timing disclosure risks in the post-response prototype. Measure remaining provider wait and report it at review.

GitHub confirmed MM-01 publication, frontend chart tests, build, backend tests, OVH deployment and public health (HTTP 200, database healthy) in turn `01a2b317-82c0-72b1-af12-3913fc24d5e5`. CI reported a Node.js 20 deprecation warning. Roadmap Organisation relayed publication to Documentation, which acknowledged in turn `01a2b319-47bf-7ad1-9e64-d765ec74e7a2`.

Roadmap Organisation retrieved Testing's completed MM-01 review in turn `01a2b30e-6036-7fa3-84b1-b7807047c860`. See V-02. Feature Implementation reports 158 backend tests and five concurrent cold/warm checks passed. Roadmap Organisation matched the app diff and ran `git diff --check`.

MM-01 memory review completed for 40 local cycles. Feature Implementation reports peak RSS 49.81 → 49.33 MiB and featured overflow retention 22.15 → 43.88 KiB. Long-term retention remains unverified.

MM-01 implementation request acknowledged by Feature Implementation in turn `01a2b309-2d2d-79d2-a9e7-7b2d5621fd09`. Testing acknowledged the start handoff in turn `01a2b30c-affa-7fc3-b0a2-a88551f156ce`.

Setup notices were acknowledged in their respective MarketMetrics chats by Feature Implementation, Testing, Documentation, GitHub and Context Management. No setup receipts are pending.

Record pending handoffs here with change ID, recipient, milestone, sent time or reference, and next follow-up. Reconcile missing receipts and missed Git events at the next relevant turn. Close each entry on confirmed receipt and link its evidence.
