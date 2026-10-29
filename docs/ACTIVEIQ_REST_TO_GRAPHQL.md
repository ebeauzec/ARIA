# Digital Advisor (Active IQ): the move from REST to GraphQL

Written 2026-10-29. Basis: NetApp's public Digital Advisor documentation (links at the end) and a read of this repository. It is about the **Digital Advisor (Active IQ) API** only. The ONTAP, Pure Storage, SANtricity and StorageGRID REST APIs that the direct collectors read are different APIs; NetApp has not announced a retirement of them (nothing was found), and they are not touched here.

## 1. What NetApp has said

- Digital Advisor is moving from REST to GraphQL as its primary API platform. The move is phased, with REST and GraphQL running side by side.
- Each REST API that is deprecated gets a notice in the API catalog, and **6 months** to move that endpoint to GraphQL. The list is in the catalog under API services > Browse > Deprecated APIs. It sits behind the NetApp sign-in, so it could not be read for this note.
- Named so far in the public release notes: the capacity forecast V2 and end-of-support REST modules are scheduled for deprecation (entry of 6 August 2025); the Health Check module was moved from the public REST API to GraphQL (release of 29 June 2026).
- GraphQL is at `https://gql.aiq.netapp.com/graphql`. Limits: 300 requests per 5 minutes per originating IP address (HTTP 429, `USER_API_RATE_LIMIT_EXCEEDED`), 60 seconds per request (HTTP 504, `REQUEST_TIMEOUT`).
- Tokens: access token 1 hour, refresh token 7 days (each refresh returns a new refresh token that must be saved), full sign-in again after 90 days. NetApp now also offers a **personal access token**: one token, chosen lifetime up to 90 days, up to ten active, no refresh step.
- No shutdown date for REST as a whole was found. The documented rule is per endpoint.

## 2. What AutoTAM calls today

All endpoints live in `api_queries.json` (nothing about the API is hard-coded elsewhere), so a change of endpoint is a data edit.

| Use | Call | API | Affected by REST retirement |
|---|---|---|---|
| Whole harvest: systems, risks, cases, contracts, capacity, health score, firmware, success plans, watchlist summaries (42 named queries) | `POST gql.aiq.netapp.com/graphql` | GraphQL | No |
| Writes: risk acknowledge/mitigate, Success Plan create/update/close, qualified version | GraphQL mutations (`/api/success-plan/mutate` and risk ack in `server.py`) | GraphQL | No |
| Token exchange (refresh token to access token) | `POST api.activeiq.netapp.com/v1/tokens/accessToken` (`rest.access_token`) | **REST** | **Yes, if NetApp retires it. Critical: nothing works without it.** |
| Watchlist discovery | `GET api.activeiq.netapp.com/v2/watchlist/list` (`rest.watchlist_list`; `server.py` around lines 2745 and 5256) | **REST** | **Yes** |
| In-app query console | `POST api.activeiq.netapp.com/v2/graphql` (`endpoints.graphql_v2`) | GraphQL served by the REST host | Possibly (host/path may change) |
| "REST diagnostics" tool (24 probes: search, health, EoS, capacity2, firmware, keystone, upgrade) | `callActiveIQAPI` in `app.js`, forwarded by the `/api/*` proxy in `server.py` | **REST** | Yes, but it is a diagnostic only; the harvest does not use it |
| Developer probe scripts in `tools/` (`aiq_discover.py`, `diag_*.py`, `probe_*.py`) | various REST paths | **REST** | Yes, but they are not part of the running product |

So the product depends on REST in exactly two places: the token exchange and the watchlist list. Everything else is already GraphQL.

## 3. What would stop working, and when

Nothing stops today. Per NetApp's rule, an endpoint stops working no earlier than 6 months after its deprecation notice.

| If this REST call goes | Effect in AutoTAM |
|---|---|
| `v1/tokens/accessToken` | Every Active IQ call fails after the current access token expires (1 hour): the harvest, the server's refresh-token handling, risk acknowledgement and Success Plan writes. The direct collection (ONTAP, Pure, SANtricity, StorageGRID) keeps working. |
| `v2/watchlist/list` | Automatic watchlist discovery stops; the harvest falls back to the configured watchlist ids, which can be stale. The harvest itself continues. |
| The REST diagnostics probes | The diagnostics page shows errors for those probes. No effect on data. |
| `v2/graphql` on the REST host | The in-app query console fails; point it at the main GraphQL endpoint. |

## 4. What replaces what

| Today (REST) | Replacement | Status |
|---|---|---|
| Watchlist list | The `watchlists` GraphQL query already in `api_queries.json` (and `summary_watchlist`) | Available now. Needs a side-by-side check that it returns the same ids and names as `results.watchlist[]`, then REST can be dropped. |
| `v2/graphql` on the REST host | `endpoints.graphql` (`gql.aiq.netapp.com`) | Available now; one line in `api_queries.json`. |
| REST diagnostics probes | GraphQL probes (the `probe_*` queries exist) or retire the tool | Design choice (section 6). |
| Token exchange | **No GraphQL equivalent is documented.** NetApp's own GraphQL token page still shows the REST call for the refresh. Alternatives: a personal access token (no refresh needed), or keep the REST call until NetApp names a replacement. | Open: depends on NetApp's deprecation list. |

## 5. How to keep everything working

**Step 0, now (no code risk).** Someone with a NetApp login reads API services > Browse > Deprecated APIs and checks whether `tokens/accessToken` or `watchlist/list` appears. This is the one fact that decides how urgent the rest is.

**Step 1, watchlists to GraphQL first.** Make discovery GraphQL-first with the REST call as fallback, compare the two results on a real account, then remove the REST call (`rest.watchlist_list`, `server.py` discovery code). Removes the second dependency.

**Step 2, one token provider.** Put the token exchange behind a single function with two modes: `refresh` (today, REST) and `pat` (personal access token, sent as the Bearer token directly). A new credential type in Settings stores a PAT with its expiry date. The existing rotation handling for refresh tokens stays. Add expiry warnings: refresh token 7 days, sign-in 90 days, PAT expiry. This removes the last hard dependency on REST for customers who choose a PAT, and costs a manual renewal every 90 days at most.

**Step 3, retarget the tools.** Point the query console at the main GraphQL endpoint. Either port the REST diagnostics to GraphQL probes or remove them. Limit the server's `/api/*` forwarding to GraphQL.

**Step 4, a safety net.**
- A test that fails when production code names the REST host for anything other than the token exchange.
- The harvest log records each REST call it makes and any `Deprecation` or `Sunset` response header, so a notice shows up in AutoTAM itself.
- GraphQL limits: the harvest is already under the 300 requests per 5 minutes per IP and 60 second limits, because it already uses GraphQL. Watchlist discovery by GraphQL adds a few calls and does not change that.
- Demo mode and the direct collectors are not affected and need no work.

**Order of effort:** step 0 (minutes), step 1 (small), step 3 (small), step 2 (medium: Settings screen, storage, expiry warnings, tests), step 4 (small).

## 6. Decisions for the owner

1. Is `tokens/accessToken` on the deprecated list? If yes, step 2 is urgent and a PAT is the path.
2. Offer a personal access token as a credential type? It trades the 7-day refresh rotation for a renewal at least every 90 days and removes the REST dependency. A manual renewal falls on the owner either way.
3. Keep the REST diagnostics tool, or retire it?

## Sources

- https://docs.netapp.com/us-en/active-iq/concept_overview_API_service.html
- https://docs.netapp.com/us-en/active-iq/reference_new_activeiq.html
- https://docs.netapp.com/us-en/digital-advisor-automation/authentication.html
- https://docs.netapp.com/us-en/digital-advisor-automation/decide-token-type.html
- https://docs.netapp.com/us-en/digital-advisor-automation/generate-pat-token.html
- https://docs.netapp.com/us-en/digital-advisor-automation/rate-query-limits.html
- https://docs.netapp.com/us-en/digital-advisor-automation/queries-mutations.html
