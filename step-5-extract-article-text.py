#!/usr/bin/env python3
import json
import os
import sys
from typing import Any, Dict, Iterable, Optional

from bs4 import BeautifulSoup
from tqdm import tqdm


def iter_input() -> Iterable[Dict[str, Any]]:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            print(f"Skipping invalid JSON line: {line!r}", file=sys.stderr)


def load_html(path: str) -> Optional[str]:
    if not path or not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read().decode("utf-8", errors="ignore")


def extract_title_and_text(html: str) -> Dict[str, str]:
    soup = BeautifulSoup(html, "html.parser")

    for tag_name in ["script", "style", "noscript"]:
        for tag in soup.find_all(tag_name):
            tag.decompose()

    for tag in soup.find_all(True):
        if getattr(tag, "attrs", None) is None:
            continue
        cls = " ".join(tag.get("class", [])).lower()
        id_ = (tag.get("id") or "").lower()
        if any(k in cls or k in id_ for k in ["nav", "footer", "header", "sidebar", "menu"]):
            tag.decompose()

    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    else:
        h1 = soup.find("h1")
        if h1:
            title = h1.get_text(strip=True)

    article = soup.find("article")
    if article:
        body_root = article
    else:
        candidates = []
        for tag_name in ["main", "div", "section"]:
            candidates.extend(soup.find_all(tag_name))
        if candidates:
            body_root = max(
                candidates,
                key=lambda el: len(el.get_text(separator=" ", strip=True)),
            )
        else:
            body_root = soup.body or soup

    paragraphs = [p.get_text(" ", strip=True) for p in body_root.find_all("p")]
    if paragraphs:
        text = "\n\n".join(paragraphs)
    else:
        text = body_root.get_text(separator="\n", strip=True)

    return {"title": title, "text": text}


def main() -> None:
    count_in = 0
    count_out = 0

    for record in tqdm(
        iter_input(),
        desc="Extracting article text",
        unit="record",
        dynamic_ncols=True,
        file=sys.stderr,
    ):
        count_in += 1
        cache_path = record.get("cache_path")
        status = record.get("status")

        title = ""
        text = ""
        error = None

        if cache_path and os.path.exists(cache_path) and (status == "200 OK" or status is None):
            try:
                html = load_html(cache_path)
                if html:
                    extracted = extract_title_and_text(html)
                    title = extracted.get("title", "") or ""
                    text = extracted.get("text", "") or ""
            except Exception as e:
                error = str(e)

        out = dict(record)
        out["title"] = title
        out["text"] = text
        if error is not None:
            out["error"] = error

        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        count_out += 1

    print(
        f"Done. Read {count_in} records, wrote {count_out} records with title/text.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
