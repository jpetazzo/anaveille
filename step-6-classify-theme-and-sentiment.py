#!/usr/bin/env python3
import json
import os
import sys
from typing import Any, Dict, Iterable, List, Tuple

from transformers import pipeline
from tqdm import tqdm


THEME_KEYWORDS = {
    "ai": [
        "artificial intelligence",
        "machine learning",
        "deep learning",
        "llm",
        "gpt",
        "transformer",
        "neural network",
        "gpu",
        "ai-powered",
    ],
    "cloud/hosting": [
        "hosting",
        "vps",
        "shared hosting",
        "cdn",
        "aws",
        "gcp",
        "azure",
        "cloud",
        "kubernetes",
        "container",
        "serverless",
        "helm",
        "bgp",
        "sql",
        "zfs",
        "noyau",
        "ryzen",
        "kubectl",
        "switch",
        "proxy",
        "wireguard",
        "tailscale",
        "prometheus",
        "backup",
        "pcie",
        "nvme",
        "ssd",
        "kernel",
        "terraform",
        "storage",
        "observability",
        "dns",
        "oidc",
        "postgres",
        "vlan",
        "vxlan",
        "systemd",
        "lvm",
        "vpn",
        "talos",
        "netbox",
    ],
    "security": [
        "vulnerability",
        "exploit",
        "breach",
        "cve",
        "ransomware",
        "attack",
        "zero-day",
        "malware",
        "tls",
        "edr",
        "certificat",
        "letsencrypt",
        "forensics",
    ],
}

MIN_TEXT_LENGTH = 500
MAX_SENTIMENT_TEXT_LENGTH = 1000
DEFAULT_ZERO_SHOT_MODEL = "valhalla/distilbart-mnli-12-3"
DEFAULT_ZERO_SHOT_BATCH_SIZE = 32
SENTIMENT_LABELS = [
    "article portrays the technology positively",
    "article portrays the technology negatively",
    "article is neutral or descriptive about the technology",
]


def iter_input() -> Iterable[Dict[str, Any]]:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            yield json.loads(line)
        except json.JSONDecodeError:
            print(f"Skipping invalid JSON line: {line!r}", file=sys.stderr)


def compute_theme(text: str) -> Tuple[str, List[str]]:
    hits_per_theme: Dict[str, List[str]] = {}
    for theme, keywords in THEME_KEYWORDS.items():
        hits: List[str] = []
        for kw in keywords:
            if kw in text:
                hits.append(kw)
        if hits:
            hits_per_theme[theme] = hits

    if not hits_per_theme:
        return "other", []

    best_theme = max(hits_per_theme.items(), key=lambda item: len(item[1]))[0]
    return best_theme, hits_per_theme[best_theme]


def build_sentiment_classifier():
    model_name = os.environ.get("ZERO_SHOT_MODEL", DEFAULT_ZERO_SHOT_MODEL)
    return pipeline(
        "zero-shot-classification",
        model=model_name,
    )


def get_batch_size() -> int:
    try:
        return max(1, int(os.environ.get("ZERO_SHOT_BATCH_SIZE", DEFAULT_ZERO_SHOT_BATCH_SIZE)))
    except ValueError:
        return DEFAULT_ZERO_SHOT_BATCH_SIZE


def _sentiment_from_result(result: Dict[str, Any]) -> Tuple[str, Dict[str, float]]:
    scores = {
        label: round(score, 4)
        for label, score in zip(result["labels"], result["scores"])
    }
    best_label = result["labels"][0]

    if best_label == SENTIMENT_LABELS[0]:
        sentiment = "positive"
    elif best_label == SENTIMENT_LABELS[1]:
        sentiment = "negative"
    else:
        sentiment = "neutral"

    return sentiment, scores


def compute_sentiment_batch(classifier, texts: List[str]) -> List[Tuple[str, Dict[str, float]]]:
    truncated = [text[:MAX_SENTIMENT_TEXT_LENGTH] for text in texts]
    results = classifier(
        truncated,
        candidate_labels=SENTIMENT_LABELS,
        multi_label=False,
    )
    if isinstance(results, dict):
        results = [results]
    return [_sentiment_from_result(result) for result in results]


def emit_record(out: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")


def flush_batch(classifier, batch_records: List[Dict[str, Any]]) -> int:
    if not batch_records:
        return 0

    sentiments = compute_sentiment_batch(
        classifier,
        [record["_sentiment_input"] for record in batch_records],
    )

    emitted = 0
    for pending, (sentiment, sentiment_scores) in zip(batch_records, sentiments):
        out = pending["_out"]
        out["sentiment"] = sentiment
        out["sentiment_keywords"] = sentiment_scores
        emit_record(out)
        emitted += 1

    batch_records.clear()
    return emitted


def main() -> None:
    count_in = 0
    count_out = 0
    sentiment_classifier = build_sentiment_classifier()
    batch_size = get_batch_size()
    pending_batch: List[Dict[str, Any]] = []

    for record in tqdm(
        iter_input(),
        desc="Classifying theme and sentiment",
        unit="record",
        dynamic_ncols=True,
        file=sys.stderr,
    ):
        count_in += 1
        status = record.get("status")
        cache_path = record.get("cache_path")
        title = record.get("title") or ""
        text = record.get("text") or ""
        message_text = record.get("message_text") or ""

        fetch_error = (status is not None and status != "200 OK") or (
            status is None and not cache_path
        )
        short_text = len(title) + len(text) < MIN_TEXT_LENGTH

        if fetch_error or short_text:
            out = dict(record)
            out["theme"] = "skipped"
            out["sentiment"] = "skipped"
            out["theme_keywords"] = []
            out["sentiment_keywords"] = {}
            emit_record(out)
            count_out += 1
        else:
            combined = " ".join([title.lower(), text.lower(), message_text.lower()])
            sentiment_input = " ".join([title, text, message_text])
            theme, theme_hits = compute_theme(combined)
            out = dict(record)
            out["theme"] = theme
            out["theme_keywords"] = theme_hits
            pending_batch.append(
                {
                    "_out": out,
                    "_sentiment_input": sentiment_input,
                }
            )
            if len(pending_batch) >= batch_size:
                count_out += flush_batch(sentiment_classifier, pending_batch)

    count_out += flush_batch(sentiment_classifier, pending_batch)

    print(
        f"Done. Read {count_in} records, wrote {count_out} classified records.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
