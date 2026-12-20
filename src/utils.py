# SPDX-FileCopyrightText: © 2022–2026 Kevin Lu
# SPDX-Licence-Identifier: LGPL-3.0-or-later
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from logging import getLogger
from os import PathLike
from platform import python_version
from time import sleep

import httpx2
from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import LiteralScalarString

logger = getLogger(__name__)


# User agents containing the substring "python" in any casing are forbidden after 2023-01-28
user_agent = f"https://github.com/DawnbrandBots/yaml-yugipedia httpx2/{httpx2.__version__} py/{python_version()}"


MAX_ATTEMPTS = 5
# Increased from 5-second default
TIMEOUT = httpx2.Timeout(30, connect=10)
# Upper bound on any single wait, including one requested by the server in Retry-After
MAX_DELAY = 120
# Transient HTTP statuses worth retrying
RETRY_STATUSES = {429, 500, 502, 503, 504}
# Transient MediaWiki API error codes worth retrying. These may arrive with HTTP 200.
RETRY_API_ERRORS = {"maxlag", "ratelimited"}
# Ask the API to refuse requests while database replicas lag by more than this many seconds, as recommended for bots.
# https://www.mediawiki.org/wiki/Manual:Maxlag_parameter
MAXLAG = 5


class MediaWikiError(Exception):
    """An error returned in the body of an API response, which otherwise looks like an empty result."""

    def __init__(self, error: dict, url: str):
        super().__init__(f"{error.get('code')}: {error.get('info')} | {url}")
        self.code = error.get("code")


def retry_delay(attempt: int, response: httpx2.Response | None = None) -> float:
    """Honour Retry-After (seconds or an HTTP date) if present, otherwise exponential backoff with jitter."""
    retry_after = response.headers.get("Retry-After") if response is not None else None
    if retry_after:
        try:
            delay = float(retry_after)
        except ValueError:
            try:
                delay = (
                    parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)
                ).total_seconds()
            except (TypeError, ValueError):
                delay = None
        if delay is not None:
            return min(max(delay, 0), MAX_DELAY)
    return 2**attempt + random.uniform(0, 1)


def get_retry(client: httpx2.Client, url: str) -> dict:
    """
    GET a MediaWiki API URL and return the decoded JSON, retrying network errors, transient HTTP statuses, malformed
    bodies, and transient API errors. Raises the last error once attempts are exhausted, and raises MediaWikiError
    immediately for other API errors so a failed request is never mistaken for an empty result.
    """
    for attempt in range(MAX_ATTEMPTS):
        final = attempt == MAX_ATTEMPTS - 1
        response = None
        try:
            response = client.get(url, follow_redirects=True, timeout=TIMEOUT)
            if response.status_code not in RETRY_STATUSES or final:
                response.raise_for_status()
                result = response.json()
                error = result.get("error")
                if error is None:
                    return result
                if error.get("code") not in RETRY_API_ERRORS or final:
                    raise MediaWikiError(error, url)
                reason = f"API error {error.get('code')}: {error.get('info')}"
            else:
                reason = f"HTTP {response.status_code}"
        except (httpx2.RequestError, ValueError) as e:
            # ValueError covers a truncated or non-JSON body, such as an HTML error page from a proxy
            if final:
                raise
            reason = f"{type(e).__name__}: {e}"
        delay = retry_delay(attempt, response)
        logger.warning(
            f"Attempt {attempt + 1}/{MAX_ATTEMPTS} failed, retrying in {delay:.1f}s | {reason} | {url}"
        )
        sleep(delay)


def query(client: httpx2.Client, url: str) -> dict:
    url += f"&maxlag={MAXLAG}"
    logger.info(url)
    result = get_retry(client, url)
    logger.debug(f"{url} | {result}")
    warnings = result.get("warnings")
    if warnings:
        logger.warning(f"{warnings} | {url}")
    return result


def write_page(yaml: YAML, page: dict, path: str | PathLike) -> None:
    pageid = page["pageid"]
    n_revisions = len(page["revisions"])
    contentformat = page["revisions"][0]["contentformat"]
    contentmodel = page["revisions"][0]["contentmodel"]
    if n_revisions != 1:
        logger.warning(f"{n_revisions} revisions | {pageid}")
    if contentformat != "text/x-wiki":
        logger.warning(f"contentformat = {contentformat} | {pageid}")
    if contentmodel != "wikitext":
        logger.warning(f"contentmodel = {contentmodel} | {pageid}")
    with open(path, mode="w", encoding="utf-8") as out:
        title = page["title"]
        logger.info(f"Writing out {path} [{title}]")
        yaml.dump(
            {
                "title": title,
                "wikitext": LiteralScalarString(page["revisions"][0]["content"]),
            },
            out,
        )


def download(
    client: httpx2.Client, yaml: YAML, continue_key: str, url: str
) -> str | None:
    result = query(client, url)
    if not result.get("batchcomplete"):
        logger.warning(f"batchcomplete != true | {url}")
    continue_value = (
        result["continue"][continue_key] if result.get("continue") else None
    )
    if "query" not in result:
        logger.warning(f"No results! | {url}")
        return
    for page in result["query"]["pages"]:
        write_page(yaml, page, f"{page['pageid']}.yaml")
    return continue_value
