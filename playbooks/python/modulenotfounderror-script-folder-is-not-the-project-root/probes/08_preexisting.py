"""Check the 85 published posts for overlap with article 86's topic and title/slug.

    python3 probes/08_preexisting.py   # GET /wp/v2/posts?per_page=100 -> results/10_preexisting.json
"""
from __future__ import annotations

import base64
import html
import json
import pathlib
import re
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "10_preexisting.json"

TITLE = "ModuleNotFoundError: the script's folder is not the project root"
SLUG = "modulenotfounderror-script-folder-is-not-the-project-root"

CORE_NEEDLES = ["modulenotfounderror", "no module named", "sys.path[0]", "sys._path0",
                "checked-hash", "unchecked-hash", "invalidation-mode", "namespace package",
                "path configuration file", "editable install", ".pth file"]
ADJACENT_NEEDLES = ["__pycache__", ".pyc", "sys.path", "site-packages", "venv", "python -m",
                    "shebang", "importerror", "pycache_prefix"]

AUTH = base64.b64encode(b"techbobby:ZZ5zKwUxA0hyyVpdZHoC62hp").decode("utf-8")
HEADERS = {"Authorization": f"Basic {AUTH}", "User-Agent": "Mozilla/5.0",
           "Accept": "application/json"}


def fetch_posts() -> list[dict]:
    url = ("https://techbobby.com/wp-json/wp/v2/posts?per_page=100&page=1"
           "&_fields=id,slug,title,excerpt,content&orderby=id&order=asc")
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.loads(response.read().decode())


def plain(fragment: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment))).strip()


def main() -> None:
    posts = fetch_posts()
    rows = []
    for post in posts:
        text = plain(post["content"]["rendered"]).lower()
        title = plain(post["title"]["rendered"])
        excerpt = plain(post.get("excerpt", {}).get("rendered", ""))
        rows.append({"id": post["id"], "slug": post["slug"], "title": title,
                     "excerpt": excerpt[:220], "chars": len(text),
                     "haystack": (title + " " + post["slug"] + " " + text).lower()})
    def hits(needles: list[str]) -> list[dict]:
        return [{"id": row["id"], "slug": row["slug"], "title": row["title"],
                 "needles": [n for n in needles if n in row["haystack"]]}
                for row in rows if any(n in row["haystack"] for n in needles)]
    core_hits = hits(CORE_NEEDLES)
    adjacent_hits = hits(ADJACENT_NEEDLES)
    recent = [{"id": row["id"], "title": row["title"], "excerpt": row["excerpt"]}
              for row in rows[-6:]]
    payload = {
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "total_posts": len(rows),
        "new_title": TITLE, "new_title_chars": len(TITLE), "new_slug": SLUG,
        "slug_collision": any(row["slug"] == SLUG for row in rows),
        "title_collision": any(row["title"].lower() == TITLE.lower() for row in rows),
        "core_needles": CORE_NEEDLES, "adjacent_needles": ADJACENT_NEEDLES,
        "core_hits": core_hits, "adjacent_hits": adjacent_hits,
        "recent_six": recent,
        "posts": [{"id": row["id"], "slug": row["slug"], "title": row["title"]} for row in rows],
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"posts={len(rows)} core_hits={len(core_hits)} adjacent_hits={len(adjacent_hits)} "
          f"slug_collision={payload['slug_collision']} title_collision={payload['title_collision']}")
    for hit in core_hits:
        print("  CORE:", hit)
    for hit in adjacent_hits[:8]:
        print("  adj:", hit["id"], hit["slug"][:46], hit["needles"])


if __name__ == "__main__":
    main()
