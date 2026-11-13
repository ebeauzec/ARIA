# Digital Advisor (Active IQ): the move from REST to GraphQL

Written 2026-10-29. Basis: NetApp's public Digital Advisor documentation (links at the end) and a read of this repository. It is about the **Digital Advisor (Active IQ) API** only. The ONTAP, Pure Storage, SANtricity and StorageGRID REST APIs that the direct collectors read are different APIs; NetApp has not announced a retirement of them (nothing was found), and they are not touched here.

## 1. What NetApp has said

- Digital Advisor is moving from REST to GraphQL as its primary API platform. The move is phased, with REST and GraphQL running side by side.
- Each REST API that is deprecated gets a notice in the API catalog, and **6 months** to move that endpoint to GraphQL. The list is in the catalog under API services > Browse > Deprecated APIs. It sits behind the NetApp sign-in, so it could not be read for this note.
- Named so far in the public release notes: the capacity forecast V2 and end-of-support REST modules are scheduled for deprecation (entry of 6 August 2025); the Health Check module was moved from the public REST API to GraphQL (release of 29 June 2026).
- GraphQL is at `https://gql.aiq.netapp.com/graphql`. Limits: 300 requests per 5 minutes per originating IP address (HTTP 429, `USER_API_RATE_LIMIT_EXCEEDED`), 60 seconds per request (HTTP 504, `REQUEST_TIMEOUT`).
- Tokens: access token 1 hour, refresh token 7 days (each refresh returns a new refresh token that must be saved), new tokens are needed at least every 90 days (NetApp advises a reminder; systems without a valid support contract drop out of responses after 90 days). NetApp now also offers a **personal access token**: one token, chosen lifetime up to 90 days, up to ten active, no refresh step.
- No shutdown date for REST as a whole was found. The documented rule is per endpoint.

## 1a. Check against NetApp's public GraphQL schema (Apollo GraphOS Studio, published 2026-10-15)

*Re-checked 2026-11-08: the published schema is still the 2026-10-15 publication, no field was added or removed, and every query validates except the known watchlist list (REST). Fields in the schema that AutoTAM does not read yet and that could be worth adding: `supportOfferings`, `systemAutoUpdates`, `GetProductMilestones`, `ONTAPSystemCapacity`, `Risk.upgradeCheckType`, port speed and plug type, drive power-on hours and slot, volume efficiency features and autosize mode, and the extra efficiency ratios.*

The schema reference at `studio.apollographql.com/public/ActiveIQ-Graph-Prd-API/variant/current/schema/reference` is public (no login) and is what `tools/validate_api_queries.py` reads.

- **Watchlists: no GraphQL way to list them.** No query, type or field lists watchlists. `watchlistId` exists only as an argument of 22 queries (systems, summary, risks, cases, customers, sites and others). The REST call `v2/watchlist/list` therefore **cannot be replaced yet**. A GraphQL answer exists only once NetApp adds one; watch the schema (the validator reports a new field the next time `watchlists` stops failing).
- **Token exchange: no GraphQL mutation for it either.** The schema does have **personal access tokens**: the mutations `createPatToken(input: {description, expiryDays})` (returns `rawToken` once), `revokeMyPatToken`, `revokePatTokens`, and the queries `myPatTokens` and `patTokens` (id, state ACTIVE/EXPIRED/REVOKED, expiresAt, lastUsedAt). Per NetApp's page a personal access token is sent as `Authorization: <token>` (no "Bearer ") and needs no refresh.

## 1b. What was changed (5.6.492)

- **Personal access token mode.** An account whose token field holds `pat:<token>` skips the REST exchange completely: `_rest("access_token")` answers locally, `_gql` sends the token without "Bearer", and every server code path that exchanges a token (the six calls of `_rest("access_token")` in `server.py`) works unchanged. A refresh token behaves exactly as before.
- **Expiry warning.** The connection check with "Also test the tokens" asks `myPatTokens` and reports the days left (warning under 14).
- **Nothing was created, stored or entered.** The owner generates the token in Digital Advisor (Quick Links > API Services > Generate Token > Personal Access Tokens, 1 to 90 days) and pastes `pat:` plus the token in Settings > Connection. Until then nothing changes.
- **Not covered:** the browser's own writes with a token saved in the browser (a personal access token is used by the server only; the browser says so), and watchlist discovery, which still uses REST (above). With a personal access token the watchlist call may be refused; the harvest then uses the configured watchlist ids or the whole account, as it does today when the call fails.

## 1c. A harvest outlasts the access token (5.6.637)

A full harvest of a large fleet takes about 75 minutes and the access token lives 1 hour (above). The harvest therefore registers its refresh token when it starts (`_auth_begin` in `server.py`), and every call it makes, on any of its threads, goes through `_auth_token`: a token older than 40 minutes is exchanged for a new one first, and a call that Active IQ still refuses (HTTP 401, or a GraphQL error that says 401) gets one new token and is repeated once (`_gql_live`, `_rest`). A new token is asked for at most once a minute, and a personal access token is never exchanged. What a refusal that a new token does not cure leaves empty is not saved over the earlier harvest: the risks and cases of the systems that came back empty, and the lists the harvest reads last, are kept from the previous harvest and named in the harvest notes in Settings (`_keep_unseen_findings`). A development server started for checks never harvests (`ARIA_NO_AUTO_HARVEST`), because it shares the data folder and the token with the real one. Check: `tests/test_harvest_token.py`.

## 2. What AutoTAM calls today

All endpoints live in `api_queries.json` (nothing about the API is hard-coded elsewhere), so a change of endpoint is a data edit.

| Use | Call | API | Affected by REST retirement |
|---|---|---|---|
| Whole harvest: systems, risks, cases, contracts, capacity, health score, firmware, success plans, watchlist summaries (45 named GraphQL entries: 34 queries and 10 mutations) | `POST gql.aiq.netapp.com/graphql` | GraphQL | No |
| Writes: risk acknowledge/mitigate, Success Plan create/update/close, qualified version | GraphQL mutations (`/api/success-plan/mutate` and risk ack in `server.py`) | GraphQL | No |
| Token exchange (refresh token to access token) | `POST api.activeiq.netapp.com/v1/tokens/accessToken` (`rest.access_token`) | **REST** | **Yes, if NetApp retires it. Critical: nothing works without it.** |
| Watchlist discovery | `GET api.activeiq.netapp.com/v2/watchlist/list` (`rest.watchlist_list`; `server.py` (`_early_watchlists` and the 'Fetch watchlists' step of the harvest)) | **REST** | **Yes** |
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
| Watchlist list | **None in the GraphQL schema** (section 1a). The `watchlists` entry in `api_queries.json` fails the schema check and is ignored. | Not possible yet. Keep REST; set the watchlist ids by hand in Settings if the REST call is retired. |
| `v2/graphql` on the REST host | `endpoints.graphql` (`gql.aiq.netapp.com`) | Available now; one line in `api_queries.json`. |
| REST diagnostics probes | GraphQL probes (the `probe_*` queries exist) or retire the tool | Design choice (section 6). |
| Token exchange | No GraphQL equivalent. Personal access token (`pat:<token>`) instead, implemented in 5.6.492 (section 1b). | Ready; the owner chooses to use it. |

## 5. How to keep everything working

**Step 0, now (no code risk).** Someone with a NetApp login reads API services > Browse > Deprecated APIs and checks whether `tokens/accessToken` or `watchlist/list` appears. This is the one fact that decides how urgent the rest is.

**Step 1, watchlists.** Cannot move to GraphQL today (section 1a). Make the harvest independent of the call instead: configured watchlist ids, or the whole account for accounts with unfiltered access, already work when it fails.

**Step 2, personal access token mode.** Done in 5.6.492 as a prefix convention (`pat:<token>` in the token field) with an expiry check. Settings has an expiry date field (5.6.493: one for the main token under Connection, one per extra account; stored as `patExpires`, a note turns amber at 14 days and red when past, and the connection check falls back to the date when Active IQ does not list the token). Still to do if wanted: optionally letting AutoTAM mint the next token itself with `createPatToken` before the old one ends (a write that creates a credential, so it needs the owner's explicit decision).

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
