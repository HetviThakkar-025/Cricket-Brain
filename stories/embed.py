"""Turn text into an embedding: a list of numbers that stands for its meaning (D-011).

The open-source model bge-m3 runs at Cloudflare, so this computer only sends text.
Cloudflare understands the openai package. The key is read from .env and never printed.
"""

import os

import openai

from ingest.settings import ENV_FILE, PROJECT_ROOT, parse_env_text

MODEL = "@cf/baai/bge-m3"
TIMEOUT_SECONDS = 20


class EmbeddingFailed(Exception):
    """The service did not answer, or the free daily amount is used up."""


def read_secret(name):
    """The value from the environment, the chosen settings file or .env, or None.

    .env comes last because .env.neon-dev holds only database settings.
    """
    if os.environ.get(name):
        return os.environ[name]
    for path in (ENV_FILE, PROJECT_ROOT / ".env"):
        if path.exists():
            value = parse_env_text(path.read_text(encoding="utf-8")).get(name)
            if value:
                return value
    return None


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
