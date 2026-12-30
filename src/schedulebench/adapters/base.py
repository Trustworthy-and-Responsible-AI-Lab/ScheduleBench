"""
Base adapter. Every model provider implements this same interface so the
rest of the code never has to care which model it's talking to.

Adding a new model = one entry in models.json; a new provider = one
subclass in providers.py.
"""

from abc import ABC, abstractmethod


class ModelAdapter(ABC):
    """One adapter per provider (anthropic, openai, google, ...)."""

    # human-readable, goes into the JSON results
    provider = "unknown"

    def __init__(self, model_id, api_key, max_tokens=64000, base_url=None,
                 request=None):
        self.model_id = model_id
        self.api_key = api_key
        self.max_tokens = max_tokens
        self.base_url = base_url
        # provider-specific generation settings (e.g. reasoning effort),
        # merged verbatim into the request body and recorded in metadata;
        # empty = the provider's defaults
        self.request = dict(request or {})

    @abstractmethod
    def generate(self, prompt, conversation=None):
        """
        Send `prompt` to the model and return its full text response.

        conversation: optional list of prior {"role", "content"} turns, used
        for the bounded few-shot retry loop. None = zero-shot, single turn.

        Returns: (response_text, raw_metadata_dict)
        """
        raise NotImplementedError

    def describe(self):
        return {"provider": self.provider, "model_id": self.model_id,
                "max_tokens": self.max_tokens, "base_url": self.base_url,
                "request": self.request}
