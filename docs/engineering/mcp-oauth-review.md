# OAuth and MCP review guide

The existing Auth Lambda serves a small Authlib application through separate REST API routes. The MCP Lambda serves buffered Streamable HTTP on its own HTTP API. The web login, register and refresh endpoints use their existing JSON contracts. The code defaults to the approved `oauth.veloclicks.com` issuer and `mcp.veloclicks.com` resource. Give staging its own domain parameters, certificate, fixture accounts, client, and Parameter Store paths. The target ChatGPT workspace, hosted ingress, and production routes have yet to be verified.

## Infrastructure and database checklist for review

- SAM templates are `aws/lambdas/template.yaml` and `aws/lambdas/template.mcp.yaml`. Auth requires an OAuth certificate ARN and config parameter path before the canonical route is mapped. The separate MCP stack requires its certificate ARN and config parameter path. Use matching `OAuthDomainName` and `McpDomainName` in both stacks. Nothing in the local test flow updates AWS.
- Apply migration `b15a7c9dd201` in the target database after approval. It adds OAuth grants, digests, transient browser transactions, counters, an active-access projection and the quota function. It leaves existing account rows and columns in place.
- Provision distinct DB roles. The OAuth role needs table and grant-ID sequence permissions in the OAuth namespace, while existing credential verification uses the existing Auth Lambda DB connection. The MCP role needs SELECT on `vc_mcp_active_access`, approved activity and analytics projections, and safe profile columns plus EXECUTE on `public.vc_mcp_admit(integer, integer)`. It needs no credential, raw OAuth table or refresh-token access. The quota function uses a fixed search path, a qualified table and explicitly revoked PUBLIC execution. Keep the migration owner and runtime roles separate.
- Use scoped SecureString parameters with the AWS-managed SSM key or separately review CMK policy. The OAuth JSON has `database_url`, `client_id`, `redirect_uri`, `client_secret_digest` and `cookie_key`. The MCP JSON has `database_url`, `client_id`, `cursor_key` and optional `calls_per_minute`. Use random high-entropy client and browser secrets. The client secret digest is lowercase SHA-256 hex. Configure ChatGPT with the original client secret and `client_secret_basic`, if offered by the target workspace. Store and transfer secret material out of band. Parameter changes require replacing warm configuration caches.
- Check that stage and custom-domain requests preserve duplicate query fields for rejection, redirects, secure cookies, issuer metadata, proxy headers and non-cacheable token responses. Keep HTTP data tracing off. Verify login, consent, code exchange, refresh and revocation inside the approved ChatGPT workspace. Check that anonymous discovery releases tool descriptions only. Test the negotiated MCP revision before enabling production. The implementation uses the maintenance SDK's initialized Streamable HTTP contract.
- The MCP function allows one concurrent read per account, enforced with a transaction advisory lock, and uses a shared quota counter with 60 calls per minute by default. Gateway and function limits cap aggregate traffic. Tool errors use fixed identifiers. Rate-limited calls return HTTP 429 with Retry-After. Assess cold starts, lock and connection waits, failure responses and existing Auth Lambda latency before rollout.

## Revocation, retention and rollback

ChatGPT can call `POST /oauth/revoke` as the registered client. Owners can visit `/oauth/disconnect` on the issuer and reauthenticate to revoke their grants. Refresh reuse revokes the family and may require reconnecting when two refreshes race. Retain spent refresh digests until their grant expires. Before enabling public traffic, arrange routine indexed cleanup of expired flows, codes and grants and past quota windows. Monitor failed OAuth requests, throttling and DB latency using sanitized logs.

For rollback, disable the MCP mapping and OAuth routes, revoke the client and grants, and remove the OAuth and MCP runtime permissions. Keep the migration in place until the rollback and retention window has passed. Existing web authentication does not depend on those tables.

## Local verification

Use a disposable PostgreSQL database named `veloclicks_oauth_test` on a private Unix socket. The integration suite creates and removes its schema, so use an empty fixture database. Install both gateway requirements, boto3, Alembic and pytest in a temporary Python 3.11 environment. Run from the repository root.

```bash
OAUTH_TEST_DSN='host=/tmp/veloclicks-oauth-postgres port=56433 dbname=veloclicks_oauth_test' \
  PYTHONPATH=aws/lambdas/auth:aws/lambdas/mcp:flask:flask/app python -m pytest aws/lambdas/tests -q
PYTHONPATH=flask python -m pytest flask/tests -q
node --test frontend/tests/*.test.mjs
sam validate --template-file aws/lambdas/template.yaml --region eu-west-2
sam validate --template-file aws/lambdas/template.mcp.yaml --region eu-west-2
```

For the framework-independent MCP suite, use the [separate MCP-only test environment](mcp-local.md). It excludes Flask deliberately.

## Historical streams and sync delegation

The optional `FlaskFunctionArn` parameter in the MCP stack enables IAM-authenticated REST API Gateway routes into the existing Veloclicks Flask Lambda. Configure that Lambda with `MCP_DELEGATE_ROLE_ARN` from the stack's `DelegatedCallerRoleArn` output, and set `MCP_OAUTH_ISSUER`, `MCP_RESOURCE` and `MCP_OAUTH_CLIENT_ID` to the same issuer, full resource URL and client ID used by the MCP Lambda. Give the Flask DB role SELECT on the existing `vc_mcp_active_access` projection if needed. The MCP DB role retains its current grants. The delegated API passes a SigV4-signed digest and Flask resolves the active account, checks activity ownership and entitlement, then fetches the streams from Strava. Verify IAM principal propagation through Zappa and keep Gateway data tracing disabled.

The same delegated API supports `sync_activities` and `get_sync_status` using the existing `activities:read` grant. Use the enqueue tool only when the rider explicitly requests an import. It reuses the manual job slot and existing worker, which imports only missing activities. Status reports the current account revision. No OAuth client changes or additional approval prompt are required.

### Terrain and distance comparisons

Request terrain alongside power and cadence from the same historical activity window.

```json
{
  "activity_id": "20986000902",
  "start_s": 600,
  "end_s": 900,
  "streams": ["watts", "cadence", "grade_smooth", "altitude", "distance"],
  "aggregation_s": 5
}
```

The window includes the start and excludes the end. Gradient (`grade_smooth`) is in percent, including negative values. Altitude is in metres. Each bucket averages the available observations for these signals. Distance is cumulative metres from the start of the ride. Each bucket returns its last observed distance, preserving that total in partial windows. Use `aggregation_s: 1` for individual observations on the elapsed-second grid. Missing observations produce null values. Requests that omit `streams` still return power, heart rate and cadence by default.

For larger terrain requests, shorten the time window or increase the bucket size if the response exceeds the size limit.
