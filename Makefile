# Slack URL analysis pipeline
# Output files: output.1.jsonl .. output.6.jsonl
# Default target: run Streamlit visualization app

PYTHON ?= python3
STREAMLIT ?= streamlit
WEBUI ?= webui.py

OLDEST_DAYS ?= 30

.PHONY: view

view: output.6.jsonl
	$(STREAMLIT) run $(WEBUI)

output.1.jsonl:
	$(PYTHON) ./step-1-download-slack-history.py --oldest-days $(OLDEST_DAYS) > $@

output.2.jsonl: output.1.jsonl
	cat output.1.jsonl | $(PYTHON) ./step-2-enrich-user-names.py > $@

output.3.jsonl: output.2.jsonl
	cat output.2.jsonl | $(PYTHON) ./step-3-filter-url-messages.py > $@

output.4.jsonl: output.3.jsonl
	cat output.3.jsonl | $(PYTHON) ./step-4-fetch-and-cache-urls.py > $@

output.5.jsonl: output.4.jsonl
	cat output.4.jsonl | $(PYTHON) ./step-5-extract-article-text.py > $@

output.6.jsonl: output.5.jsonl
	cat output.5.jsonl | $(PYTHON) ./step-6-classify-theme-and-sentiment.py > $@
