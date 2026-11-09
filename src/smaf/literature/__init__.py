"""Literature discovery and bibliographic verification adapters."""

from .providers import (
    CrossrefClient,
    LiteratureAPIError,
    OpenAlexClient,
    ReferenceVerifier,
    TavilyClient,
)

__all__ = [
    "CrossrefClient",
    "LiteratureAPIError",
    "OpenAlexClient",
    "ReferenceVerifier",
    "TavilyClient",
]
