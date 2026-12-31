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
                    "image_alt": "",
                }
        elif tag == "img" and self.anchor:
            self.anchor["image_alt"] = attributes.get("alt", "").strip()

    def handle_data(self, data):
        if self.anchor and data.strip():
            self.anchor["text"].append(data.strip())

    def handle_endtag(self, tag):
        if tag != "a" or not self.anchor:
            return
        name = self.anchor["label"] or self.anchor["image_alt"]
        if not name and self.anchor["text"]:
            name = self.anchor["text"][0]
        name = " ".join(name.split())
        if name:
            self.apps.append((self.anchor["id"], name))
        self.anchor = None


def fetch_developer_apps():
    request = urllib.request.Request(
        DEVELOPER_URL,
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
                raise RuntimeError(f"Google Play returned HTTP {response.status}")
            html = response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError(f"Could not fetch Google Play developer page: {error}") from error

    parser = DeveloperPageParser()
    parser.feed(html)
    discovered = {}
    for app_id, name in parser.apps:
        discovered[app_id] = name
    if not discovered:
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
        discovered = fetch_developer_apps()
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
