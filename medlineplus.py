"""
medlineplus.py — looking up health topics on MedlinePlus.

MedlinePlus is run by the U.S. National Library of Medicine. Its Health
Topics web service takes a search term and returns matching topic pages as
XML. We use those pages as the ONLY sources the model is allowed to cite.

Docs: https://medlineplus.gov/about/developers/webservices/

Privacy rule: this file only ever receives general search terms such as
"type 2 diabetes" or "low blood sugar". It never sees the user's notes.
"""

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
# html / re      -> clean the HTML tags out of titles and summaries
# requests       -> make the web request
# defusedxml     -> parse XML safely (protects against malicious XML tricks
#                   that the standard library parser does not block)
import html
import re

import requests
from defusedxml import ElementTree


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
SEARCH_URL = "https://wsearch.nlm.nih.gov/ws/query"

# How many topic pages to keep for each search term. A few is plenty;
# more pages would make the prompt longer without adding much.
RESULTS_PER_TERM = 3

# Summaries can be long. We keep the first part, which is where MedlinePlus
# puts the overview. This only shortens reference text, never the user's log.
MAX_SUMMARY_CHARS = 1200

# Give up on MedlinePlus after this many seconds instead of hanging the app.
TIMEOUT_SECONDS = 15

# A generic name for our client. It identifies the software, not the user.
HEADERS = {"User-Agent": "before-the-visit-prototype"}


# ---------------------------------------------------------------------------
# Cleaning text
# ---------------------------------------------------------------------------
def _clean(text: str) -> str:
    """Turn MedlinePlus's HTML-flavoured text into plain text.

    MedlinePlus wraps search hits in tags like <span class="qt0">diabetes</span>
    and uses <p> and <li> for paragraphs. We remove every tag, decode
    things like &amp;, and squash extra whitespace.
    """
    text = html.unescape(text or "")              # &lt;p&gt;  ->  <p>
    text = re.sub(r"</?span[^>]*>", "", text)      # highlight tags: just remove
    text = re.sub(r"<[^>]+>", " ", text)           # <p>, <li> etc  ->  space
    text = html.unescape(text)                     # decode anything left inside
    text = re.sub(r"\s+", " ", text)               # squash extra whitespace
    return re.sub(r"\s+([?.,!:;])", r"\1", text).strip()  # "diabetes ?" -> "diabetes?"


# ---------------------------------------------------------------------------
# Searching one term
# ---------------------------------------------------------------------------
def search_topics(term: str) -> list[dict]:
    """Search MedlinePlus for one term and return a list of topics.

    Each topic is {"title": ..., "summary": ..., "url": ...}.
    Raises requests.RequestException if MedlinePlus can't be reached.
    """
    # 1. Ask MedlinePlus. `requests` URL-encodes the term for us.
    params = {"db": "healthTopics", "term": term, "retmax": RESULTS_PER_TERM}
    response = requests.get(SEARCH_URL, params=params, headers=HEADERS,
                            timeout=TIMEOUT_SECONDS)
    response.raise_for_status()

    # 2. Parse the XML. Each result is a <document url="..."> element
    #    containing <content name="title"> and <content name="FullSummary">.
    root = ElementTree.fromstring(response.content)

    topics = []
    for doc in root.iter("document"):
        url = doc.get("url", "")

        # Only accept links that really point at MedlinePlus.
        if not url.startswith("https://medlineplus.gov/"):
            continue

        # Pull the named fields out of this <document>.
        fields = {c.get("name"): c.text for c in doc.findall("content")}

        topics.append({
            "title": _clean(fields.get("title")),
            "summary": _clean(fields.get("FullSummary"))[:MAX_SUMMARY_CHARS],
            "url": url,
        })
    return topics


# ---------------------------------------------------------------------------
# Searching several terms
# ---------------------------------------------------------------------------
def gather_topics(terms: list[str]) -> list[dict]:
    """Search every term and combine the results, without duplicates.

    Different terms often return the same page (for example "diabetes"
    and "type 2 diabetes"), so we keep each URL only once.
    """
    seen_urls = set()
    combined = []
    for term in terms:
        for topic in search_topics(term):
            if topic["url"] not in seen_urls:
                seen_urls.add(topic["url"])
                combined.append(topic)
    return combined
