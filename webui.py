#!/usr/bin/env python3
"""
Streamlit app to explore classified URL records.
Filter by theme/sentiment, search, and drill down to improve keyword matching.
Run: streamlit run view-classified.py
"""
import html
import json
import random
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DEFAULT_DATA_PATH = "output.6.jsonl"

TEXT_PREVIEW_LEN = 120
TEXT_TOOLTIP_LEN = 500
POSITIVE_LABEL = "article portrays the technology positively"
NEGATIVE_LABEL = "article portrays the technology negatively"
NEUTRAL_LABEL = "article is neutral or descriptive about the technology"


@st.cache_data
def load_data(path: str) -> pd.DataFrame:
    p = Path(path)
    if not p.exists():
        return pd.DataFrame()
    rows = []
    with open(p, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return pd.DataFrame(rows)


def extract_sentiment_scores(value) -> dict[str, float]:
    if not isinstance(value, dict):
        return {}
    scores: dict[str, float] = {}
    for label, score in value.items():
        try:
            scores[str(label)] = float(score)
        except (TypeError, ValueError):
            continue
    return scores


def derive_sentiment(
    raw_sentiment: str,
    sentiment_result,
    min_score: float,
    min_gap: float,
) -> str:
    if raw_sentiment == "skipped":
        return "skipped"

    scores = extract_sentiment_scores(sentiment_result)
    if not scores:
        return raw_sentiment

    pos = scores.get(POSITIVE_LABEL, 0.0)
    neg = scores.get(NEGATIVE_LABEL, 0.0)

    if pos >= min_score and (pos - neg) >= min_gap:
        return "positive"
    if neg >= min_score and (neg - pos) >= min_gap:
        return "negative"
    return "neutral"


def prepare_sentiment_view(
    df: pd.DataFrame,
    sentiment_mode: str,
    min_score: float,
    min_gap: float,
) -> pd.DataFrame:
    prepared = df.copy()
    prepared["raw_sentiment"] = prepared["sentiment"].fillna("").astype(str)
    if sentiment_mode == "Derived":
        prepared["display_sentiment"] = prepared.apply(
            lambda row: derive_sentiment(
                str(row.get("raw_sentiment") or ""),
                row.get("sentiment_keywords"),
                min_score,
                min_gap,
            ),
            axis=1,
        )
    else:
        prepared["display_sentiment"] = prepared["raw_sentiment"]
    return prepared


def apply_filters(
    df: pd.DataFrame,
    themes: list[str],
    sentiments: list[str],
    posters: list[str],
    search: str,
) -> pd.DataFrame:
    mask = pd.Series(True, index=df.index)
    if "all" not in themes:
        mask &= df["theme"].isin(themes)
    if "all" not in sentiments:
        mask &= df["display_sentiment"].isin(sentiments)
    if "all" not in posters:
        poster_series = df["username"].fillna(df["user"]).fillna("unknown").astype(str)
        mask &= poster_series.isin(posters)
    if search:
        combined = (
            df["url"].fillna("").astype(str)
            + " "
            + df["title"].fillna("").astype(str)
            + " "
            + df["text"].fillna("").astype(str)
        )
        mask &= combined.str.lower().str.contains(search.lower(), regex=False)
    return df[mask]


def render_review_page(df: pd.DataFrame) -> None:
    theme_opts = ["all"] + sorted(df["theme"].dropna().unique().tolist())
    sentiment_opts = ["all"] + sorted(df["display_sentiment"].dropna().unique().tolist())
    poster_series = df["username"].fillna(df["user"]).fillna("unknown").astype(str)
    poster_opts = ["all"] + sorted(poster_series.unique().tolist())

    themes = st.sidebar.multiselect(
        "Theme",
        theme_opts,
        default=["other"],
        key="theme_filter_review",
    )
    sentiments = st.sidebar.multiselect(
        "Sentiment",
        sentiment_opts,
        default=["neutral"],
        key="sentiment_filter_review",
    )
    posters = st.sidebar.multiselect(
        "Poster",
        poster_opts,
        default=["all"],
        key="poster_filter_review",
    )
    search = st.sidebar.text_input("Search URL / title / text", key="search_review")

    filtered = apply_filters(df, themes, sentiments, posters, search)
    if len(filtered) > 0:
        filtered = filtered.sample(frac=1, random_state=random.randint(0, 2**31 - 1))
    st.write(f"**{len(filtered)}** records")

    table_html = """
    <div style="height: 100%; overflow-y: auto;">
    <table style="width: 100%; border-collapse: collapse; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; font-size: 14px;">
    <thead><tr>
    <th style="text-align: left; padding: 8px; border-bottom: 1px solid #ccc; position: sticky; top: 0; background: white;">Who</th>
    <th style="text-align: left; padding: 8px; border-bottom: 1px solid #ccc; position: sticky; top: 0; background: white;">URL</th>
    <th style="text-align: left; padding: 8px; border-bottom: 1px solid #ccc; position: sticky; top: 0; background: white;">Theme</th>
    <th style="text-align: left; padding: 8px; border-bottom: 1px solid #ccc; position: sticky; top: 0; background: white;">Sentiment</th>
    <th style="text-align: left; padding: 8px; border-bottom: 1px solid #ccc; position: sticky; top: 0; background: white;">Text</th>
    </tr></thead><tbody>
    """
    for _, row in filtered.iterrows():
        who = html.escape(str(row.get("username") or row.get("user") or ""))
        url_val = str(row.get("url") or "")
        url_cell = f'<a href="{html.escape(url_val)}" target="_blank">{html.escape(url_val[:60] + ("..." if len(url_val) > 60 else ""))}</a>' if url_val else ""
        theme_val = str(row.get("theme") or "")
        theme_kw = row.get("theme_keywords") or []
        if isinstance(theme_kw, list):
            theme_tooltip = ", ".join(str(k) for k in theme_kw)
        else:
            theme_tooltip = str(theme_kw)
        theme_cell = f'<span title="{html.escape(theme_tooltip or "(no keywords matched)")}" style="cursor: help;">{html.escape(theme_val)}</span>'

        sentiment_val = str(row.get("display_sentiment") or row.get("sentiment") or "")
        raw_sentiment = str(row.get("raw_sentiment") or row.get("sentiment") or "")
        sentiment_result = row.get("sentiment_keywords") or {}
        numeric_items = list(extract_sentiment_scores(sentiment_result).items())
        numeric_items.sort(key=lambda item: item[1], reverse=True)
        if numeric_items:
            parts = [f"{label}: {score:.4f}" for label, score in numeric_items]
            if raw_sentiment != sentiment_val:
                sentiment_tooltip = (
                    f"Displayed: {sentiment_val}\n"
                    f"Raw model label: {raw_sentiment}\n\n"
                    "Inference scores\n" + "\n".join(parts)
                )
            else:
                sentiment_tooltip = (
                    f"Model label: {raw_sentiment}\n\n"
                    "Inference scores\n" + "\n".join(parts)
                )
        else:
            sentiment_tooltip = str(sentiment_result) if sentiment_result else "(no inference details)"
        sentiment_cell = f'<span title="{html.escape(sentiment_tooltip)}" style="cursor: help;">{html.escape(sentiment_val)}</span>'
        full_text = str(row.get("text") or "").replace("\n", " ")
        preview = full_text[:TEXT_PREVIEW_LEN] + ("..." if len(full_text) > TEXT_PREVIEW_LEN else "")
        tooltip = full_text[:TEXT_TOOLTIP_LEN] + ("..." if len(full_text) > TEXT_TOOLTIP_LEN else "")
        text_cell = f'<span title="{html.escape(tooltip)}" style="cursor: help;">{html.escape(preview)}</span>' if preview else ""
        table_html += f"<tr><td style='padding: 8px; border-bottom: 1px solid #eee;'>{who}</td>"
        table_html += f"<td style='padding: 8px; border-bottom: 1px solid #eee;'>{url_cell}</td>"
        table_html += f"<td style='padding: 8px; border-bottom: 1px solid #eee;'>{theme_cell}</td>"
        table_html += f"<td style='padding: 8px; border-bottom: 1px solid #eee;'>{sentiment_cell}</td>"
        table_html += f"<td style='padding: 8px; border-bottom: 1px solid #eee; max-width: 300px; overflow: hidden; text-overflow: ellipsis;'>{text_cell}</td></tr>"
    table_html += "</tbody></table></div>"
    # Use components.v1.html so title tooltips work (st.markdown strips them)
    full_html = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="margin: 0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;">{table_html}</body>
    </html>
    """
    st.components.v1.html(full_html, height=850, scrolling=True)

def render_charts_page(df: pd.DataFrame) -> None:
    search = st.sidebar.text_input("Search URL / title / text", key="search_charts")
    normalize_bars = st.sidebar.toggle("Normalize chart bar heights", value=False)

    filtered = apply_filters(df, ["all"], ["all"], ["all"], search)
    st.write(f"**{len(filtered)}** records")
    if filtered.empty:
        st.info("No data to chart with the current filters.")
        return

    chart_df = filtered.copy()
    chart_df["poster"] = chart_df["username"].fillna(chart_df["user"]).fillna("unknown")
    grouped = (
        chart_df.groupby(["theme", "poster", "display_sentiment"], dropna=False)
        .size()
        .reset_index(name="count")
    )

    themes = grouped["theme"].dropna().unique().tolist()
    themes.sort()
    click_selection = alt.selection_point(
        name="bar_click",
        fields=["theme", "poster", "display_sentiment"],
        on="click",
        empty=False,
        clear=False,
    )

    color_scale = alt.Scale(
        domain=["positive", "neutral", "negative", "skipped"],
        range=["#2ca02c", "#7f7f7f", "#d62728", "#bcbd22"],
    )

    for theme in themes:
        theme_df = grouped[grouped["theme"] == theme].copy()
        total_df = (
            theme_df.groupby("display_sentiment", dropna=False)["count"]
            .sum()
            .reset_index()
        )
        total_df["theme"] = theme
        total_df["poster"] = "Total"
        theme_df = pd.concat([total_df, theme_df], ignore_index=True)
        totals = (
            theme_df.groupby("poster", dropna=False)["count"]
            .sum()
            .sort_values(ascending=False)
        )
        order = ["Total"] + [poster for poster in totals.index.tolist() if poster != "Total"]
        totals_df = totals.reset_index()
        totals_df.columns = ["poster", "total_count"]
        if normalize_bars:
            totals_df["label_y"] = 1.02
            y_encoding = alt.Y(
                "count:Q",
                stack="normalize",
                title="Share of posts",
                axis=alt.Axis(format="%"),
            )
            chart_height = 320
        else:
            max_total = float(totals_df["total_count"].max()) if not totals_df.empty else 0.0
            totals_df["label_y"] = totals_df["total_count"] + max(1.0, max_total * 0.02)
            y_encoding = alt.Y("count:Q", title="Posts")
            chart_height = 320

        st.subheader(f"Theme: {theme}")
        bars = (
            alt.Chart(theme_df)
            .mark_bar()
            .add_params(click_selection)
            .encode(
                x=alt.X("poster:N", sort=order, title="Poster"),
                y=y_encoding,
                color=alt.Color("display_sentiment:N", scale=color_scale, title="Sentiment"),
                tooltip=[
                    alt.Tooltip("theme:N", title="Theme"),
                    alt.Tooltip("poster:N", title="Poster"),
                    alt.Tooltip("display_sentiment:N", title="Sentiment"),
                    alt.Tooltip("count:Q", title="Posts"),
                ],
            )
            .properties(height=chart_height)
        )
        labels = (
            alt.Chart(totals_df)
            .mark_text(align="center", baseline="bottom", dy=-2)
            .encode(
                x=alt.X("poster:N", sort=order),
                y=alt.Y("label_y:Q"),
                text=alt.Text("total_count:Q", format=".0f"),
                tooltip=[alt.Tooltip("poster:N", title="Poster"), alt.Tooltip("total_count:Q", title="Posts")],
            )
        )
        chart = (bars + labels).resolve_scale(y="shared")
        event = st.altair_chart(
            chart,
            width="stretch",
            key=f"theme_chart_{theme}",
            on_select="rerun",
            selection_mode="bar_click",
        )
        clicked_filter = event["selection"]["bar_click"]
        if clicked_filter:
            st.session_state["next"] = dict(
                page = "Review table",
                theme_filter_review = [clicked_filter[0]["theme"]],
                sentiment_filter_review = [clicked_filter[0]["display_sentiment"]],
                poster_filter_review = [clicked_filter[0]["poster"]]
            )
            if st.session_state["next"]["poster_filter_review"] == ["Total"]:
                st.session_state["next"]["poster_filter_review"] = ["all"]
            st.rerun()


def main() -> None:
    st.set_page_config("Slack URL analysis", layout="wide")
    st.title("Slack URL analysis")
    if "page" not in st.session_state:
        st.session_state["page"] = "Charts"
        st.session_state["theme_filter_review"] = ["all"]
        st.session_state["sentiment_filter_review"] = ["all"]
        st.session_state["poster_filter_review"] = ["all"]
    if "next" in st.session_state:
        st.session_state.update(st.session_state["next"])
        del st.session_state["next"]

    data_path = st.sidebar.text_input("Data file", value=DEFAULT_DATA_PATH)
    if not data_path:
        data_path = DEFAULT_DATA_PATH

    df = load_data(data_path)
    if df.empty:
        st.error(f"No data found at {data_path}. Run the pipeline first.")
        st.info("Usage: streamlit run view-classified.py")
        return

    page = st.sidebar.radio("Page", ["Review table", "Charts"], key="page")

    st.sidebar.header("Filters")
    sentiment_mode = st.sidebar.radio(
        "Sentiment mode",
        ["Raw", "Derived"],
        index=1,
    )
    min_score = st.sidebar.slider(
        "Derived: min positive/negative score",
        min_value=0.0,
        max_value=1.0,
        value=0.2,
        step=0.01,
    )
    min_gap = st.sidebar.slider(
        "Derived: min polarity gap",
        min_value=0.0,
        max_value=1.0,
        value=0.1,
        step=0.01,
    )

    prepared_df = prepare_sentiment_view(df, sentiment_mode, min_score, min_gap)

    if page == "Review table":
        render_review_page(prepared_df)
    else:
        render_charts_page(prepared_df)

    st.sidebar.divider()
    st.sidebar.caption("Use the Charts page to compare posters by theme and sentiment.")


if __name__ == "__main__":
    main()
