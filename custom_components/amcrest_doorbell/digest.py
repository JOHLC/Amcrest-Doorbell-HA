"""HTTP digest authentication helper."""

from __future__ import annotations

import hashlib
import os
import time

import aiohttp
from aiohttp.client_exceptions import ClientError
from aiohttp.client_reqrep import ClientResponse
from yarl import URL


class DigestAuth:
    """HTTP digest authentication helper."""

    def __init__(
        self,
        username: str,
        password: str,
        session: aiohttp.ClientSession,
        previous: dict | None = None,
    ) -> None:
        if previous is None:
            previous = {}

        self.username = username
        self.password = password
        self.session = session
        self.last_nonce = previous.get("last_nonce", "")
        self.nonce_count = previous.get("nonce_count", 0)
        self.challenge = previous.get("challenge")
        self.args: dict = {}

    async def request(self, method: str, url: str, *, headers: dict | None = None, **kwargs) -> ClientResponse:
        """Make an HTTP request using digest auth when challenged."""
        if headers is None:
            headers = {}

        self.args = {"method": method, "url": url, "headers": headers, "kwargs": kwargs}

        if self.challenge:
            headers["AUTHORIZATION"] = self._build_digest_header(method.upper(), url)

        response = await self.session.request(method, url, headers=headers, **kwargs)
        if response.status == 401:
            return await self._handle_401(response)
        return response

    def _build_digest_header(self, method: str, url: str) -> str:
        realm = self.challenge["realm"]
        nonce = self.challenge["nonce"]
        qop = self.challenge.get("qop")
        algorithm = self.challenge.get("algorithm", "MD5").upper()
        opaque = self.challenge.get("opaque")

        if qop and not (qop == "auth" or "auth" in qop.split(",")):
            raise ClientError(f"Unsupported qop value: {qop}")

        if algorithm in {"MD5", "MD5-SESS"}:
            hash_fn = hashlib.md5
        elif algorithm == "SHA":
            hash_fn = hashlib.sha1
        else:
            return ""

        def digest(value: str) -> str:
            return hash_fn(value.encode()).hexdigest()

        def keyed_digest(secret: str, data: str) -> str:
            return digest(f"{secret}:{data}")

        path = URL(url).path_qs
        a1 = f"{self.username}:{realm}:{self.password}"
        a2 = f"{method}:{path}"

        ha1 = digest(a1)
        ha2 = digest(a2)

        if nonce == self.last_nonce:
            self.nonce_count += 1
        else:
            self.nonce_count = 1

        self.last_nonce = nonce
        nonce_count = f"{self.nonce_count:08x}"
        cnonce_data = "".join(
            [str(self.nonce_count), nonce, time.ctime(), os.urandom(8).decode(errors="ignore")]
        ).encode()
        cnonce = hashlib.sha1(cnonce_data).hexdigest()[:16]

        if algorithm == "MD5-SESS":
            ha1 = digest(f"{ha1}:{nonce}:{cnonce}")

        if qop:
            nonce_bits = ":".join([nonce, nonce_count, cnonce, "auth", ha2])
            response_digest = keyed_digest(ha1, nonce_bits)
        else:
            response_digest = keyed_digest(ha1, f"{nonce}:{ha2}")

        base = ", ".join(
            [
                f'username="{self.username}"',
                f'realm="{realm}"',
                f'nonce="{nonce}"',
                f'uri="{path}"',
                f'response="{response_digest}"',
                f'algorithm="{algorithm}"',
            ]
        )
        if opaque:
            base += f', opaque="{opaque}"'
        if qop:
            base += f', qop="auth", nc={nonce_count}, cnonce="{cnonce}"'

        return f"Digest {base}"

    async def _handle_401(self, response: ClientResponse) -> ClientResponse:
        auth_header = response.headers.get("www-authenticate", "")
        parts = auth_header.split(" ", 1)
        if parts[0].lower() == "digest" and len(parts) > 1:
            response.close()
            self.challenge = parse_key_value_list(parts[1])
            return await self.request(
                self.args["method"],
                self.args["url"],
                headers=self.args["headers"],
                **self.args["kwargs"],
            )
        return response


def parse_pair(pair: str) -> tuple[str, str]:
    """Parse a digest header key/value pair."""
    key, value = pair.strip().split("=", 1)
    if value[-1] == ",":
        value = value[:-1]
    if value[0] == value[-1] == '"':
        value = value[1:-1]
    return key, value


def parse_key_value_list(header: str) -> dict[str, str]:
    """Parse the digest challenge header into a dictionary."""
    return {key: value for key, value in (parse_pair(item) for item in header.split(","))}