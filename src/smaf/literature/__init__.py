"""Literature discovery, bibliographic verification and append-only project records."""

from .providers import (
    CrossrefClient,
    LiteratureAPIError,
    OpenAlexClient,
    ReferenceVerifier,
    TavilyClient,
)
from .registry import LiteratureRegistry

__all__ = [
    "CrossrefClient",
    "LiteratureAPIError",
    "LiteratureRegistry",
    "OpenAlexClient",
    "ReferenceVerifier",
    "TavilyClient",
]
