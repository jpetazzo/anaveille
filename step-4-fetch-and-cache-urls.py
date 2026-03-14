#!/usr/bin/env python3
import hashlib
import json
import os
import sys
from typing import Any, Dict, Iterable, Optional, Tuple
from urllib.parse import urlparse

import requests
from tqdm import tqdm


DEFAULT_CACHE_DIR = "cache"
DEFAULT_TIMEOUT = 20


def get_cache_dir() -> str:
    return os.environ.get("CACHE_DIR", DEFAULT_CACHE_DIR)


def get_timeout() -> int:
    try:
        return int(os.environ.get("HTTP_TIMEOUT", DEFAULT_TIMEOUT))
    except ValueError:
        return DEFAULT_TIMEOUT


def ensure_cache_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def cache_key_for_url(url: str) -> Tuple[str, str]:
    """
    Return (cache_key, cache_path) for a given URL following the plan:
    host_sha1(url).html inside the cache directory.
    """
    parsed = urlparse(url)
    host = parsed.netloc or "unknownhost"
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    cache_key = f"{host}_{digest}"
    cache_path = os.path.join(get_cache_dir(), f"{cache_key}.html")
    return cache_key, cache_path


def iter_input() -> Iterable[Dict[str, Any]]:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            print(f"Skipping invalid JSON line: {line!r}", file=sys.stderr)


def fetch_url(url: str) -> Tuple[Optional[str], Optional[bytes]]:
    """Fetch the URL and return (status, content). Status is 'CODE Reason' or exception string. Content is None on error or non-200."""
    timeout = get_timeout()
    headers = {
        "User-Agent": "slackanalysis-url-fetcher/1.0 (+https://example.com)",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
        status = f"{resp.status_code} {resp.reason}"
        content = resp.content if resp.status_code == 200 else None
        return status, content
    except Exception as e:  # noqa: BLE001
        return str(e), None


def main() -> None:
    cache_dir = get_cache_dir()
    ensure_cache_dir(cache_dir)

    seen: Dict[str, Dict[str, Any]] = {}
    count_in = 0
    count_out = 0

    for record in tqdm(
        iter_input(),
        desc="Fetching and caching URLs",
        unit="url",
        dynamic_ncols=True,
        file=sys.stderr,
    ):
        count_in += 1
        url = record.get("url")
        if not url:
            print("Skipping record without 'url' field.", file=sys.stderr)
            continue

        cache_key, cache_path = cache_key_for_url(url)

        if cache_key in seen:
            meta = seen[cache_key]
        else:
            if os.path.exists(cache_path):
                meta = {
                    "status": None,
                    "cache_path": cache_path,
                }
            else:
                status, content = fetch_url(url)
                if content is not None:
                    try:
                        with open(cache_path, "wb") as f:
                            f.write(content)
                    except Exception:  # noqa: BLE001
                        pass

                meta = {
                    "status": status,
                    "cache_path": cache_path if os.path.exists(cache_path) else None,
                }

            seen[cache_key] = meta

        out = dict(record)
        out.update(
            {
                "cache_key": cache_key,
                "cache_path": meta.get("cache_path"),
                "status": meta.get("status"),
            }
        )
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        count_out += 1

    print(
        f"Done. Read {count_in} URL records, wrote {count_out} records with cache metadata.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
