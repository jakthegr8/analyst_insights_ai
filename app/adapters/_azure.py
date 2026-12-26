"""What the Azure adapters share: one sign-in, and one way to call a REST route.

The adapters sign in with Microsoft Entra ID: the Azure sign-in of an engineer on a laptop, the
managed identity of the web application in Azure. Nothing here reads a key
(docs/specs/15-azure-adapters.md).
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from typing import Any

import aiohttp
from azure.core import AsyncPipelineClient
from azure.core.exceptions import AzureError, ClientAuthenticationError
from azure.core.pipeline.policies import AsyncBearerTokenCredentialPolicy, AsyncRetryPolicy
from azure.core.pipeline.transport import AioHttpTransport
from azure.core.rest import HttpRequest
from azure.identity.aio import DefaultAzureCredential

from app.log import log
from contracts.ports import Unavailable

AI_SCOPE = "https://cognitiveservices.azure.com/.default"
SEARCH_SCOPE = "https://search.azure.com/.default"

# shortcut: one wait that the service asks for can still be longer than this limit, because the
# policy sleeps it in full before it gives up. Cut the wait when a question hangs on it.
RETRY_LIMIT_S = 60

# A user reads for longer than the default idle time, and a new connection costs two round trips.
# The services end an idle connection later than this, so the client ends it first: after 122 s
# (search) and 131 s (the Foundry resource), measured on 2026-12-25. The file store keeps the
# 15 s of its library: the check of the list files uses it every 5 s.
IDLE_S = 60

# The library sends a POST again after a reply of 500, 503 or 504, and after a reply that names a
# wait (`Retry-After`): not when the service ended the connection in the moment of the request. A
# POST that only reads is safe to send again. With these keys it goes out once more when the
# connection ended or was not made (a connection that is not made in time is waited for twice),
# and, as a GET, up to 3 more times after a reply of 408, 429 or 502. One that got no reply in
# time does not go out again: a question waits for its read timeout once.
READ_AGAIN: dict[str, Any] = {"retry_on_methods": ("POST",), "retry_read": 0, "retry_connect": 1}

NO_SIGN_IN = "No Azure sign-in was found: sign in with `az login`, or give the app an identity"


# The Azure libraries log the text of a failed sign-in, which can name the tenant. With no
# handler of their own, Python prints such a line to the console, outside the JSON log.
logging.getLogger("azure").addHandler(logging.NullHandler())


@cache
def credential() -> DefaultAzureCredential:
    """The one credential of the process. It caches its tokens.

    It reads no client secret from the environment: the application holds no key.
    """
    return DefaultAzureCredential(exclude_environment_credential=True)


async def close_credential() -> None:
    """Close the credential, if one was made. A later call makes a new one."""
    if credential.cache_info().currsize:
        await credential().close()
        credential.cache_clear()


def fault(
    service: str, message: str, *, status: object = None, error: Exception | None = None
) -> Unavailable:
    """The error of the contract, and one `service_fault` line: the loader and a record keep
    the class of an error only, so the log is where an engineer finds the status."""
    log(
        "service_fault",
        level=logging.WARNING,
        service=service,
        error=type(error).__name__ if error else None,
        status=status,
    )
    return Unavailable(message)


def unavailable(service: str, error: Exception) -> Unavailable:
    """The error of the contract for a fault of a service. It holds no detail of the reply."""
    status = getattr(error, "status_code", None)
    if isinstance(error, ClientAuthenticationError):
        return fault(service, f"{service}: {NO_SIGN_IN}", status=status, error=error)
    message = f"{service} did not answer: {type(error).__name__}"
    return fault(service, message, status=status, error=error)


class Transport(AioHttpTransport):  # type: ignore[misc]  # the library gives the class no type
    """The HTTP transport of an Azure client. Its session keeps an idle connection for `IDLE_S`."""

    session: aiohttp.ClientSession | None

    async def open(self) -> None:
        # As the library does, the session is made at the first call and not sooner: a connector
        # needs the event loop, and a command-line tool builds its adapters before the loop runs.
        if not self.session and not self._has_been_opened:
            self.session = aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(keepalive_timeout=IDLE_S),
                # What the library sets for a session of its own: the proxy of the environment,
                # no cookie, and a compressed reply that the library unpacks itself.
                trust_env=self._use_env_settings,
                cookie_jar=aiohttp.DummyCookieJar(),
                auto_decompress=False,
            )
        await super().open()


@dataclass(frozen=True)
class Reply:
    status: int
    headers: Mapping[str, str]
    body: Any  # the JSON body; None when the reply is not JSON
    content: bytes  # the bytes of the reply, for a file such as a picture


class AiRest:
    """Calls the REST routes of the Foundry resource that no client library here covers."""

    def __init__(self, ai_url: str) -> None:
        self._base = ai_url.rstrip("/")
        self._client: AsyncPipelineClient[HttpRequest, Any] = AsyncPipelineClient(
            self._base,
            policies=[
                # The service asks for a wait with `Retry-After`; the policy follows it, and
                # makes no further try once the call has taken `RETRY_LIMIT_S` in all.
                AsyncRetryPolicy(
                    retry_total=3,
                    retry_backoff_factor=0.5,
                    retry_backoff_max=8,
                    timeout=RETRY_LIMIT_S,
                ),
                AsyncBearerTokenCredentialPolicy(credential(), AI_SCOPE),
            ],
            transport=Transport(),
        )

    async def call(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
        json: Any = None,
        content: bytes | None = None,
        content_type: str | None = None,
        headers: Mapping[str, str] | None = None,
        timeout_s: float = 30.0,
        reads: bool = False,
    ) -> Reply:
        """One call. `path` starts with `/`, or is a whole address of this resource. `reads` says
        that a POST changes nothing at the service: see `READ_AGAIN`.

        A status of 500 or more, 408 or 429 raises `Unavailable`. Any other status comes back:
        the caller decides what a 400 means.
        """
        if not path.startswith(("/", f"{self._base}/")):
            # The token of the resource goes to no other host.
            raise ValueError("The path is not a route of the resource")
        url = path if path.startswith(f"{self._base}/") else f"{self._base}{path}"
        sent = {**(headers or {}), **({"Content-Type": content_type} if content_type else {})}
        request = HttpRequest(
            method, url, params=dict(params or {}), json=json, content=content, headers=sent
        )
        try:
            response = await self._client.send_request(
                request,
                connection_timeout=10,
                read_timeout=timeout_s,
                **(READ_AGAIN if reads else {}),
            )
        except AzureError as error:
            raise unavailable("The AI resource", error) from None
        if response.status_code >= 500 or response.status_code in (408, 429):
            code = response.status_code
            message = f"The AI resource answered with the status {code}"
            raise fault("The AI resource", message, status=code)
        headers_out = dict(response.headers)
        is_json = "json" in response.headers.get("Content-Type", "").lower()
        try:
            body = response.json() if is_json and response.content else None
        except ValueError:
            message = "The AI resource gave a reply that is not JSON"
            raise fault("The AI resource", message, status=response.status_code) from None
        return Reply(response.status_code, headers_out, body, response.content)

    async def aclose(self) -> None:
        await self._client.close()
