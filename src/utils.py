# SPDX-FileCopyrightText: © 2022–2026 Kevin Lu
# SPDX-Licence-Identifier: LGPL-3.0-or-later
import random
from logging import getLogger
from platform import python_version
from time import sleep

import httpx2
from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import LiteralScalarString

logger = getLogger(__name__)


# User agents containing the substring "python" in any casing are forbidden after 2023-01-28
user_agent = f"https://github.com/DawnbrandBots/yaml-yugipedia httpx2/{httpx2.__version__} py/{python_version()}"


def get_retry(client: httpx2.Client, url: str) -> httpx2.Response:
    for retry in range(5):
        try:
            return client.get(url, follow_redirects=True)
        except httpx2.RequestError as e:
            logger.warning(f"TRY {retry}\t{e}\t{url}")
            sleep(random.uniform(1 + retry, 2 + retry))


def download(
    client: httpx2.Client, yaml: YAML, continue_key: str, url: str, skip_condition=None
) -> str | None:
    logger.info(url)
    response = client.get(url, follow_redirects=True)
    response.raise_for_status()
    result = response.json()
    logger.debug(f"{url} | {result}")
    if not result.get("batchcomplete"):
        logger.warning(f"batchcomplete != true | {url}")
    warnings = result.get("warnings")
    if warnings:
        logger.warning(f"{warnings} | {url}")
    continue_value = (
        result["continue"][continue_key] if result.get("continue") else None
    )
    if "query" not in result:
        logger.warning(f"No results! | {url}")
        return
    for page in result["query"]["pages"]:
        pageid = page["pageid"]
        if skip_condition is not None and skip_condition(page):
            logger.debug(f"Skipping {pageid} | {url}")
            continue
        n_revisions = len(page["revisions"])
        contentformat = page["revisions"][0]["contentformat"]
        contentmodel = page["revisions"][0]["contentmodel"]
        if n_revisions != 1:
            logger.warning(f"{n_revisions} revisions | {pageid} | {url}")
        if contentformat != "text/x-wiki":
            logger.warning(f"contentformat = {contentformat} | {pageid} | {url}")
        if contentmodel != "wikitext":
            logger.warning(f"contentmodel = {contentmodel} | {pageid} | {url}")
        with open(f"{pageid}.yaml", mode="w", encoding="utf-8") as out:
            title = page["title"]
            logger.info(f"Writing out {pageid}.yaml [{title}] | {url}")
            yaml.dump(
                {
                    "title": title,
                    "wikitext": LiteralScalarString(page["revisions"][0]["content"]),
                },
                out,
            )
    return continue_value
