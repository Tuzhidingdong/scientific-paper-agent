"""Literature discovery and bibliographic verification adapters."""

from .providers import (
    CrossrefClient,
    LiteratureAPIError,
    LiteratureRegistry,
    OpenAlexClient,
    ReferenceVerifier,
    TavilyClient,
)

__all__ = [
    "CrossrefClient",
    "LiteratureAPIError",
    "LiteratureRegistry",
    "OpenAlexClient",
    "ReferenceVerifier",
    "TavilyClient",
]
