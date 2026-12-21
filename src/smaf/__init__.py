"""SMAF deterministic support utilities."""

from . import editorial_gates
from . import literature
from .literature import (
    fetch_canonical_record,
    render_bibliography,
    select_references,
    verify_bibliography,
    verify_reference,
)
from .editorial_gates import (
    audit_docx,
    audit_docx_colours,
    audit_docx_typography,
    check_cross_section_consistency,
    citation_order_monotonic_gate,
    citation_superscript_report,
    constant_collision_report,
    docx_text,
    equation_numbering_report,
    find_code_scientific_notation,
    phi_glyph_report,
    scan_jargon,
    cjk_character_gate,
    raw_float_precision_gate,
    heading_structure_gate,
    docx_markup_leak_gate,
    deprecated_registry_gate,
    load_deprecated_registry,
    methods_citation_completeness_gate,
    DEFAULT_METHODS_KEYWORDS,
)

__version__ = "0.1.0"

__all__ = [
    "editorial_gates",
    "literature",
    "select_references",
    "fetch_canonical_record",
    "render_bibliography",
    "verify_reference",
    "verify_bibliography",
    "audit_docx",
    "audit_docx_colours",
    "audit_docx_typography",
    "check_cross_section_consistency",
    "citation_order_monotonic_gate",
    "citation_superscript_report",
    "constant_collision_report",
    "docx_text",
    "equation_numbering_report",
    "find_code_scientific_notation",
    "phi_glyph_report",
    "scan_jargon",
    "cjk_character_gate",
    "raw_float_precision_gate",
    "heading_structure_gate",
    "docx_markup_leak_gate",
    "deprecated_registry_gate",
    "load_deprecated_registry",
    "methods_citation_completeness_gate",
    "DEFAULT_METHODS_KEYWORDS",
]
