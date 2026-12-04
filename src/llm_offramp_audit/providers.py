"""Candidate endpoints. URLs and residency notes are documentary, not a legal opinion."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Provider:
    id: str
    display_name: str
    base_url: str
    default_model: str
    env_key: str
    default_api_key: str
    billing: str
    currency: str
    apply_eu_multiplier: bool
    where: str
    docs_url: str
    summary: str


def catalog() -> dict[str, Provider]:
    return {provider.id: provider for provider in PROVIDERS}


def get_provider(provider_id: str) -> Provider:
    found = catalog().get(provider_id)
    if found is None:
        known = ", ".join(catalog())
        raise KeyError(f"unknown provider {provider_id!r}. Known ids: {known}")
    return found


def with_base_url(provider: Provider, base_url: str) -> Provider:
    return replace(provider, base_url=base_url.rstrip("/"))


PROVIDERS: tuple[Provider, ...] = (
    Provider(
        id="mistral-eu",
        display_name="Mistral La Plateforme, EU endpoint",
        base_url="https://api.eu.mistral.ai/v1",
        default_model="mistral-small-2603",
        env_key="MISTRAL_API_KEY",
        default_api_key="",
        billing="api_usd",
        currency="USD",
        apply_eu_multiplier=True,
        where="EU inference endpoint (EU and EFTA data centers, per Mistral's regional-inference docs)",
        docs_url="https://docs.mistral.ai/inference/regional-inference",
        summary=(
            "api.eu.mistral.ai is Mistral's EU regional endpoint. Their docs say inference "
            "for that endpoint runs in EU and EFTA data centers, billed at 1.1x list price. "
            "Account, API keys, billing, and other control-plane data may still be processed "
            "outside that region. Regional endpoints do not offer every global feature "
            "(stateful Agents, Batch, and the Files API are called out as unavailable). "
            "Confirm the model is listed on the EU endpoint before you send production traffic."
        ),
    ),
    Provider(
        id="scaleway-paris",
        display_name="Scaleway Generative APIs (serverless)",
        base_url="https://api.scaleway.ai/v1",
        default_model="mistral-small-3.2-24b-instruct-2506",
        env_key="SCW_SECRET_KEY",
        default_api_key="",
        billing="api_eur",
        currency="EUR",
        apply_eu_multiplier=False,
        where="Paris, France, for serverless models on api.scaleway.ai",
        docs_url="https://www.scaleway.com/en/docs/generative-apis/faq/",
        summary=(
            "Scaleway's Generative APIs FAQ says serverless models are hosted in a Paris "
            "data center and that models served from api.scaleway.ai stay in Europe. "
            "The same FAQ recommends Dedicated Deployment when processing must stay in a "
            "single region. Their privacy note describes a default zero-data-retention "
            "posture for prompt content, with a documented exception: request bodies that "
            "trigger abuse or rare server errors may be kept for up to two weeks to debug. "
            "List prices on the pricing page are in euros. This tool does not convert them "
            "unless you set eur_to_usd in pricing.yaml."
        ),
    ),
    Provider(
        id="ollama-local",
        display_name="Ollama on a machine you control",
        base_url="http://127.0.0.1:11434/v1",
        default_model="qwen2.5:7b",
        env_key="",
        default_api_key="ollama",
        billing="self_hosted",
        currency="USD",
        apply_eu_multiplier=False,
        where="Wherever that machine is. The local server is not an EU product by itself.",
        docs_url="https://docs.ollama.com/api/openai-compatibility",
        summary=(
            "Ollama's OpenAI-compatible local API is http://127.0.0.1:11434/v1. "
            "The OpenAI client requires some API key string; the local server ignores it. "
            "Residency is the location of the computer running Ollama. Ollama also documents "
            "a hosted cloud API at https://ollama.com/v1. This provider entry does not use "
            "that cloud API. A self-hosted API list price of zero is not a saving: power, "
            "hardware, and operations are not priced here."
        ),
    ),
    Provider(
        id="hetzner-vllm",
        display_name="vLLM on a VM you run (Hetzner or otherwise)",
        base_url="http://127.0.0.1:8000/v1",
        default_model="meta-llama/Llama-3.1-8B-Instruct",
        env_key="",
        default_api_key="EMPTY",
        billing="self_hosted",
        currency="USD",
        apply_eu_multiplier=False,
        where="The region of the VM. Hetzner Cloud EU locations include Falkenstein, Nuremberg, and Helsinki.",
        docs_url="https://docs.vllm.ai/en/latest/serving/openai_compatible_server/",
        summary=(
            "Hetzner Cloud does not publish a token-priced LLM API in the docs this tool "
            "cites. This entry is a generic OpenAI-compatible vLLM server. vLLM's compatible "
            "server is commonly bound to port 8000; pass --base-url with the host you actually "
            "started. Hetzner's location page lists EU sites in Falkenstein (fsn1), Nuremberg "
            "(nbg1), and Helsinki (hel1), plus US and Singapore sites that are not an EU "
            "residency choice. Check the model license before you serve weights. Compute cost "
            "is not estimated."
        ),
    ),
)
