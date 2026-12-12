"""Call the IAM-protected Veloclicks API without forwarding the OAuth bearer."""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from shared_activities.delegation import GRANT_HEADER, MAX_DELEGATED_BYTES
from shared_activities.training_reads import ReadError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class DelegatedAPI:
    def __init__(self, base, region):
        origin = urlsplit(base)
        suffix = f".execute-api.{region}.amazonaws.com"
        if (origin.scheme != "https" or not origin.netloc.endswith(suffix)
                or not origin.netloc.removesuffix(suffix).isalnum()
                or origin.query or origin.fragment or origin.path != "/delegated"):
            raise ValueError("invalid_delegated_api_url")
        self.base = base
        self.region = region
        self.opener = build_opener(NoRedirect())

    def _request(self, digest, method, path):
        import boto3
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        from botocore.exceptions import BotoCoreError

        url = self.base + "/strava/mcp-delegated" + path
        body = b"" if method == "POST" else None
        request = AWSRequest(method=method, url=url, data=body,
                             headers={GRANT_HEADER: digest, "Accept": "application/json"})
        try:
            credentials = boto3.Session().get_credentials().get_frozen_credentials()
            SigV4Auth(credentials, "execute-api", self.region).add_auth(request)
            with self.opener.open(Request(url, data=body, headers=dict(request.headers), method=method),
                                  timeout=7) as response:
                raw = response.read(MAX_DELEGATED_BYTES + 1)
            if len(raw) > MAX_DELEGATED_BYTES:
                raise ReadError("response_too_large_reduce_window")
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ReadError("veloclicks_api_unavailable")
            return result
        except HTTPError as error:
            with error:
                status = error.code
                raw = error.read(512)
            try:
                code = json.loads(raw).get("error")
            except (ValueError, AttributeError):
                code = None
            errors = {
                400: {"invalid_stream_window", "invalid_stream_types"},
                401: {"invalid_token"},
                403: {"insufficient_scope"},
                404: {"activity_not_found", "streams_unavailable"},
                409: {"strava_reconnect"},
                422: {"response_too_large_reduce_window"},
                429: {"rate_limited"},
            }
            if status == 429:
                raise ReadError("rate_limited") from None
            if isinstance(code, str) and code in errors.get(status, ()):
                raise ReadError(code) from None
            raise ReadError("veloclicks_api_unavailable") from None
        except ReadError:
            raise
        except (URLError, OSError, ValueError, BotoCoreError, AttributeError, TypeError):
            raise ReadError("veloclicks_api_unavailable") from None

    def streams(self, digest, activity_id, start_s, end_s, streams, aggregation_s):
        if not 0 < activity_id < 2**63:
            raise ReadError("activity_not_found")
        query = urlencode({"start_s": start_s, "end_s": end_s, "types": ",".join(streams),
                           "aggregation_s": aggregation_s})
        return self._request(digest, "GET", f"/activity/{activity_id}/streams?{query}")

    def sync(self, digest):
        return self._request(digest, "POST", "/sync")

    def sync_status(self, digest):
        return self._request(digest, "GET", "/sync/status")
