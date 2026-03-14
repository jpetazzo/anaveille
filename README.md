# Ana Veille

Ana Veille is a small analysis pipeline to:
- extract all the URLs shared in a Slack channel,
- determine what these URLs talk about (among a small list of topics),
- determine if the linked articles have a positive/negative/neutral stance,
- provide a web UI to visualize and drill down into the results.

Each step is performed by an independant Python script that reads JSONL data on stdin, and writes enriched JSONL data on stdout.

## Usage

Install requirements:

```bash
pip install -r requirements.txt
```

You also need Slack XOXC and XOXD tokens (browser session tokens) and channel ID, exported as:

```bash
export SLACK_XOXC_TOKEN="xoxc-..."
export SLACK_XOXD_TOKEN="xoxd-..."
export SLACK_CHANNEL="C12345678"
```

Optional environment variables:

- `SLACK_API_URL` – override API base (e.g. `https://your-workspace.slack.com/api` for xoxc/xoxd auth)
- `CACHE_DIR` (default: `cache`)
- `HTTP_TIMEOUT` (default: `20`, in seconds)

## Makefile

A Makefile facilitates running the pipeline. The default target starts the Streamlit app:

```bash
make                # builds all JSONL files and runs the webui with streamlit
make output.6.jsonl # builds output.6.jsonl from output.5.jsonl (and so on)
make output.1.jsonl # builds output.1.jsonl (requires SLACK_* env vars)
```

Use Makefile variable `OLDEST_DAYS` when building `output.1.jsonl`, to crawl messages for the past N days; for instance, to get messages from the last two years:

```bash
make OLDEST_DAYS=730
```

## What is each step doing?

### Step 1 – download Slack history

Script: `step-1-download-slack-history.py`

Output: `output.1.jsonl`

Fetches messages from a Slack channel and writes one minimal JSON object per message to stdout:

- `ts`: message timestamp
- `user`: sender user id
- `text`: message text
- `channel`: channel id

Usage example:

```bash
./step-1-download-slack-history.py --oldest-days 730 > output.1.jsonl
```

You can also use `--oldest` and `--latest` (Slack ts or Unix seconds string).

### Step 2 – enrich with usernames

Script: `step-2-enrich-user-names.py`

Input: `output.1.jsonl`  
Output: `output.2.jsonl`

Reads step 1 JSONL from stdin, calls Slack `users.info` for each unique user ID, and adds:

- `username`: real name or handle (from Slack) for the `user` ID

Requires the same `SLACK_XOXC_TOKEN` and `SLACK_XOXD_TOKEN` as step 1.

Example:

```bash
cat output.1.jsonl | ./step-2-enrich-user-names.py > output.2.jsonl
```

### Step 3 – filter URL messages

Script: `step-3-filter-url-messages.py`

Input: `output.2.jsonl`  
Output: `output.3.jsonl`

Reads enriched messages from stdin, finds URLs in `text` (including Slack `<https://...|label>` format), and outputs one record per URL:

- `ts`, `human_ts`, `user`, `username`, `channel`
- `url`
- `message_text`

Example:

```bash
cat output.2.jsonl | ./step-3-filter-url-messages.py > output.3.jsonl
```

### Step 4 – fetch and cache URLs

Script: `step-4-fetch-and-cache-urls.py`

Input: `output.3.jsonl`  
Output: `output.4.jsonl`

Reads URL records from stdin, fetches each unique URL once, stores HTML in `cache/`, and augments each record with:

- `cache_key`
- `cache_path`
- `status`: HTTP status (e.g. `"200 OK"`) or exception string

Example:

```bash
cat output.3.jsonl | ./step-4-fetch-and-cache-urls.py > output.4.jsonl
```

Subsequent runs reuse existing files in `cache/` instead of refetching.

### Step 5 – extract article text

Script: `step-5-extract-article-text.py`

Input: `output.4.jsonl`  
Output: `output.5.jsonl`

Reads records with `cache_path` from stdin, parses the cached HTML with BeautifulSoup, and outputs the same records plus:

- `title`
- `text`

Example:

```bash
cat output.4.jsonl | ./step-5-extract-article-text.py > output.5.jsonl
```

### Step 6 – classify theme and sentiment

Script: `step-6-classify-theme-and-sentiment.py`

Input: `output.5.jsonl`  
Output: `output.6.jsonl`

Reads records with `title`/`text` from stdin and adds:

- `theme`: `"ai"`, `"cloud/hosting"`, `"security"`, `"other"`, or `"skipped"` (fetch error or text < 500 chars)
- `sentiment`: `"positive"`, `"negative"`, `"neutral"`, or `"skipped"`
- `theme_keywords`: list of matched theme keywords
- `sentiment_keywords`: zero-shot model scores by label

Sentiment is classified locally with a zero-shot model. By default the script uses `valhalla/distilbart-mnli-12-3`.
You can override that with:

```bash
export ZERO_SHOT_MODEL="valhalla/distilbart-mnli-12-3"
export ZERO_SHOT_BATCH_SIZE="8"
```

Example:

```bash
cat output.5.jsonl | ./step-6-classify-theme-and-sentiment.py > output.6.jsonl
```

### View and drill down (Streamlit)

Script: `webui.py`

Interactive app with two pages:
- `Review table`: scroll through rows with URL, poster, theme, sentiment, and text previews
- `Charts`: one stacked bar chart per theme, with one bar per poster split by sentiment

```bash
make
# or: streamlit run webui.py
```

By default it loads `output.6.jsonl`. Use the sidebar to change the data file path.

You can further explore any of the intermediate files with tools like `jq`.
