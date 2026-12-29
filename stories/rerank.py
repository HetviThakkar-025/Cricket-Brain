"""Put search results in a better order with a second model (D-011, D-020).

bge-reranker-base reads the question and one text together, which is slower than
comparing embeddings but can be more exact. In a first check on 10 questions it
did not help, so search does not use it unless asked.
"""

import json
import urllib.error
import urllib.request

from ingest.settings import read_secret

MODEL = "@cf/baai/bge-reranker-base"
TIMEOUT_SECONDS = 10


def call_reranker(question, texts):
    """Return a list of {"id": position in texts, "score": number}."""
    account, token = read_secret("CLOUDFLARE_ACCOUNT_ID"), read_secret("CLOUDFLARE_API_TOKEN")
    request = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{MODEL}",
        data=json.dumps({"query": question, "contexts": [{"text": text} for text in texts]}).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response)["result"]["response"]


def rerank(question, chunks, call=call_reranker):
    """The same chunks, best first. When the service fails, the order stays as it was."""
    if not chunks:
        return chunks
    try:
        scores = call(question, [chunk["title"] + "\n" + chunk["text"] for chunk in chunks])
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError):
        return chunks
    best_first = [chunks[row["id"]] for row in sorted(scores, key=lambda row: -row["score"])]
    # The service may leave some out; they stay at the end.
    return best_first + [chunk for chunk in chunks if chunk not in best_first]
