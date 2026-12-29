"""Turn text into an embedding: a list of numbers that stands for its meaning (D-011).

The open-source model bge-m3 runs at Cloudflare, so this computer only sends text.
Cloudflare understands the openai package. The key is read from .env and never printed.
"""

import openai

from ingest.settings import read_secret

MODEL = "@cf/baai/bge-m3"
TIMEOUT_SECONDS = 20


class EmbeddingFailed(Exception):
    """The service did not answer, or the free daily amount is used up."""


def embed_texts(texts):
    """Return one embedding per text, in the same order."""
    account, token = read_secret("CLOUDFLARE_ACCOUNT_ID"), read_secret("CLOUDFLARE_API_TOKEN")
    if not account or not token:
        raise EmbeddingFailed("CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN is not set.")
    client = openai.OpenAI(api_key=token, timeout=TIMEOUT_SECONDS, max_retries=0,
                           base_url=f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1")
    try:
        response = client.embeddings.create(model=MODEL, input=texts, encoding_format="float")
    except openai.OpenAIError as error:
        # The full message can contain the account id, so keep only the kind of error.
        status = getattr(error, "status_code", None)
        raise EmbeddingFailed(f"{type(error).__name__}" + (f" (status {status})" if status else "")) from error
    embeddings = [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
    if len(embeddings) != len(texts):
        raise EmbeddingFailed(f"Sent {len(texts)} texts but received {len(embeddings)} embeddings.")
    return embeddings
