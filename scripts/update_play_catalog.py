#!/usr/bin/env python3
"""Merge newly listed SoloProno apps into the static-site catalog."""

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "apps.json"
DEVELOPER_ID = "SoloProno"
DEVELOPER_URL = (
    "https://play.google.com/store/apps/developer?"
    + urllib.parse.urlencode({"id": DEVELOPER_ID, "hl": "en", "gl": "US"})
)


def normalize_name(value):
    return " ".join(value.casefold().split())


class DeveloperPageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.apps = []
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "a":
            href = attributes.get("href", "")
            if "/store/apps/details" not in href:
                return
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
            app_id = query.get("id", [""])[0]
            if re.fullmatch(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+", app_id):
                self.anchor = {
                    "id": app_id,
                    "label": attributes.get("aria-label", "").strip(),
                    "text": [],
                }

    def handle_data(self, data):
        if self.anchor and data.strip():
            self.anchor["text"].append(data.strip())

    def handle_endtag(self, tag):
        if tag != "a" or not self.anchor:
            return
        name = self.anchor["label"]
        if not name and self.anchor["text"]:
            name = self.anchor["text"][0]
        name = " ".join(name.split())
        if normalize_name(name) == "thumbnail image":
            name = ""
        self.apps.append((self.anchor["id"], name))
        self.anchor = None


class AppDetailsParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.meta_title = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta":
            key = (
                attributes.get("property", "")
                or attributes.get("name", "")
                or attributes.get("itemprop", "")
            ).casefold()
            if key in {"og:title", "name", "application-name"}:
                self.meta_title = attributes.get("content", "").strip()
        elif tag == "title":
            self.in_title = True

    def handle_data(self, data):
        if self.in_title and data.strip():
            self.title += data.strip()

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False


def fetch_html(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (compatible; SoloPronoCatalogUpdater/1.0; "
                "+https://github.com/tuyenctbk/tuyenctbk.github.io)"
            )
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError(f"Google Play returned HTTP {response.status} for {url}")
            return response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError(f"Could not fetch Google Play page: {error}") from error


def fetch_app_title(app_id):
    url = "https://play.google.com/store/apps/details?" + urllib.parse.urlencode(
        {"id": app_id, "hl": "en", "gl": "US"}
    )
    parser = AppDetailsParser()
    parser.feed(fetch_html(url))
    name = parser.meta_title or parser.title
    name = re.sub(r"\s*[-–]\s*Apps on Google Play\s*$", "", name, flags=re.IGNORECASE)
    return " ".join(name.split())


def fetch_developer_apps(known_ids=()):
    parser = DeveloperPageParser()
    parser.feed(fetch_html(DEVELOPER_URL))
    known_ids = set(known_ids)
    discovered = {}
    for app_id, name in parser.apps:
        if app_id in known_ids:
            continue
        if not name:
            name = fetch_app_title(app_id)
        if not name:
            raise RuntimeError(f"Could not extract a title for Play Store app {app_id}.")
        discovered[app_id] = name

    if not discovered and not parser.apps:
        raise RuntimeError(
            "No app listings were found; Google Play may have changed its page format."
        )
    return discovered


def main():
    try:
        apps = json.loads(CATALOG.read_text(encoding="utf-8"))
        if not isinstance(apps, list):
            raise RuntimeError("apps.json must contain a JSON array.")

        known_ids = {app.get("appId") for app in apps if app.get("appId")}
        known_names = {normalize_name(app["name"]) for app in apps}
        discovered = fetch_developer_apps(known_ids)
        additions = []

        for app_id, name in discovered.items():
            if app_id in known_ids or normalize_name(name) in known_names:
                continue
            additions.append(
                {
                    "name": name,
                    "category": "Utilities",
                    "desc": "A SoloProno app. Open Google Play for details.",
                    "appId": app_id,
                    "storeUrl": (
                        "https://play.google.com/store/apps/details?"
                        + urllib.parse.urlencode({"id": app_id})
                    ),
                }
            )
            known_names.add(normalize_name(name))

        if additions:
            apps.extend(additions)
            CATALOG.write_text(
                json.dumps(apps, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print(
            f"Found {len(discovered)} Play Store apps; "
            f"added {len(additions)} new app(s)."
        )
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Catalog update failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
