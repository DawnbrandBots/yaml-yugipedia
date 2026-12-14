# SPDX-FileCopyrightText: © 2022–2026 Kevin Lu
# SPDX-Licence-Identifier: LGPL-3.0-or-later
import logging
import random
import sys
from time import sleep
from urllib.parse import quote

import httpx2
from ruamel.yaml import YAML

from utils import download, user_agent


def skip_condition(page) -> bool:
    return "categories" not in page


def main():
    if len(sys.argv) < 2:
        sys.exit(
            f"Usage: {sys.argv[0]} <category> <start time: MediaWiki timestamp> [grccontinue]"
        )
    logging.basicConfig(level=logging.INFO)
    with httpx2.Client(http2=True, headers={"User-Agent": user_agent}) as client:
        yaml = YAML()
        # Escape | as %7C ahead of time, otherwise httpx2 will attempt to encode the URL and double encode the category parameter
        url = "https://yugipedia.com/api.php?format=json&formatversion=2&action=query&generator=recentchanges&prop=revisions%7Ccategories&grctype=new%7Cedit%7Ccategorize&grctoponly=true&grclimit=50&grcnamespace=0&grcdir=newer&rvprop=content&cllimit=max"
        url += f"&clcategories=Category:{sys.argv[1]}"
        url += f"&grcstart={sys.argv[2]}"
        if len(sys.argv) > 3:
            grccontinue = sys.argv[3]
        else:
            grccontinue = download(client, yaml, "grccontinue", url, skip_condition)
        while grccontinue is not None:
            logging.info(f"grccontinue = {grccontinue}")
            sleep(random.uniform(1, 2))
            # URL encode first to prevent httpx2 from doing so and double-encoding earlier parts of the URL
            grcurl = f"{url}&grccontinue={quote(grccontinue)}"
            grccontinue = download(client, yaml, "grccontinue", grcurl, skip_condition)


if __name__ == "__main__":
    main()
