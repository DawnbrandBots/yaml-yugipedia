# SPDX-FileCopyrightText: © 2022–2026 Kevin Lu
# SPDX-Licence-Identifier: LGPL-3.0-or-later
import logging
import random
import sys
from pathlib import Path
from time import sleep
from urllib.parse import quote, unquote

import httpx2
from ruamel.yaml import YAML

from utils import query, user_agent, write_page


CLCATEGORIES_LIMIT = 50


def category_title(category: str) -> str:
    """
    Normalised category page title, as it appears in API results, for a URL-encoded category name.

    The URL-encoded name is passed verbatim in clcategories, but the API returns categories annotating each page with
    normalised titles, e.g. Yu-Gi-Oh!_Master_Duel_Forbidden_%26_Limited_Lists comes back as
    Category:Yu-Gi-Oh! Master Duel Forbidden & Limited Lists. Decode the name and replace underscores with spaces so
    those titles can be mapped back to output directories.
    """
    return f"Category:{unquote(category).replace('_', ' ')}"


def read_categories(filename: str) -> dict[str, Path]:
    """
    Read URL-encoded category names (without the Category: prefix) one per line.
    Returns a map from each category name to its output directory, wikitext/<category>.
    """
    with open(filename, encoding="utf-8") as f:
        categories = [category for line in f if (category := line.strip())]
    if len(categories) > CLCATEGORIES_LIMIT:
        sys.exit(
            f"{len(categories)} categories exceeds the clcategories limit of {CLCATEGORIES_LIMIT}"
        )
    directories = {}
    for category in categories:
        directory = Path("wikitext", category)
        if not directory.is_dir():
            sys.exit(
                f"{directory} does not exist. Run the download workflow for this category first."
            )
        directories[category] = directory
    return directories


def write_pages(yaml: YAML, pages: dict[int, dict], directories: dict[str, Path]):
    for pageid, page in pages.items():
        for category in page["categories"]:
            directory = directories.get(category["title"])
            if directory is None:
                logging.warning(f"Unexpected {category['title']} | {pageid}")
                continue
            write_page(yaml, page, directory / f"{pageid}.yaml")


def main():
    if len(sys.argv) < 3:
        sys.exit(
            f"Usage: {sys.argv[0]} <category | categories file> <start time: MediaWiki timestamp> [grccontinue]\n"
            "With a URL-encoded category name (without the Category: prefix), writes to the current directory.\n"
            "With a file of URL-encoded category names one per line,\n"
            "writes to ./wikitext/<category>/ for each category in the file."
        )
    logging.basicConfig(level=logging.INFO)
    if Path(sys.argv[1]).is_file():
        categories = read_categories(sys.argv[1])
    else:
        categories = {sys.argv[1]: Path(".")}
    # Map from category page title, as it appears in API results, to the output directory
    directories = {
        category_title(category): directory
        for category, directory in categories.items()
    }
    with httpx2.Client(http2=True, headers={"User-Agent": user_agent}) as client:
        yaml = YAML()
        # Escape | as %7C ahead of time, otherwise httpx2 will attempt to encode the URL and double encode the category parameter
        url = "https://yugipedia.com/api.php?format=json&formatversion=2&action=query&generator=recentchanges&prop=revisions%7Ccategories&grctype=new%7Cedit%7Ccategorize&grctoponly=true&grclimit=50&grcnamespace=0&grcdir=newer&rvprop=content&cllimit=max"
        # The generator returns all changed pages regardless of clcategories, which only filters the categories
        # annotating each page, so one set of recentchanges calls covers all categories
        url += "&clcategories=" + "%7C".join(
            f"Category:{category}" for category in categories
        )
        url += f"&grcstart={sys.argv[2]}"
        if len(sys.argv) > 3:
            continuation = {"grccontinue": sys.argv[3], "continue": "grccontinue||"}
        else:
            continuation = {}
        # Pages accumulated across responses for the current generator batch. When there are more categories
        # (clcontinue) or revisions (rvcontinue) to fetch for the batch, the same pages are returned again with the
        # remaining properties, and batchcomplete is only set on the response that finishes the batch.
        pages = {}
        while True:
            # URL encode first to prevent httpx2 from doing so and double-encoding earlier parts of the URL
            request_url = url + "".join(
                f"&{key}={quote(value)}" for key, value in continuation.items()
            )
            result = query(client, request_url)
            if "query" not in result:
                logging.warning(f"No results! | {request_url}")
            for page in result.get("query", {}).get("pages", []):
                merged = pages.setdefault(
                    page["pageid"],
                    {
                        "pageid": page["pageid"],
                        "title": page["title"],
                        "categories": [],
                        "revisions": [],
                    },
                )
                merged["categories"] += page.get("categories", [])
                merged["revisions"] += page.get("revisions", [])
            continuation = result.get("continue")
            if result.get("batchcomplete") or continuation is None:
                write_pages(yaml, pages, directories)
                pages = {}
            if continuation is None:
                break
            logging.info(f"continue = {continuation}")
            sleep(random.uniform(1, 2))


if __name__ == "__main__":
    main()
