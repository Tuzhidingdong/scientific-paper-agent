"""Literature integrity and reference-selection gates."""
from .canonical import (
    fetch_canonical_record, normalize_and_deduplicate_dois,
    render_bibliography, save_canonical_registry,
)
from .clients import CrossrefClient, LiteratureClient, LiteratureHTTPError
from .selector import DEFAULT_PREFERRED_ISSNS, select_references
from .verifier import verify_bibliography, verify_reference

__all__ = [
    "CrossrefClient",
    "DEFAULT_PREFERRED_ISSNS",
    "LiteratureClient",
    "LiteratureHTTPError",
    "fetch_canonical_record",
    "normalize_and_deduplicate_dois",
    "render_bibliography",
    "save_canonical_registry",
    "select_references",
    "verify_bibliography",
    "verify_reference",
]
