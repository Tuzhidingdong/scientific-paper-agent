"""SMAF deterministic support utilities."""

from . import editorial_gates
from . import delivery_gate
from . import literature
from .literature import (
    fetch_canonical_record,
    normalize_and_deduplicate_dois,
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
    citation_coverage_gate,
    docx_figure_placement_gate,
    DEFAULT_METHODS_KEYWORDS,
    html_markup_leak_gate,
    docx_heading_structure_gate,
)

from .table_sanitizer import sanitize_table, round_numeric
from .journal_profile_gate import author_voice_gate, journal_profile_audit, manuscript_depth_gate
from .contract_audit import audit_figure_table_contract, inject_dynamic_si_counts
from .delivery_gate import run_delivery_gate, validate_ref_verify_report, governance_mode_gate
from .manuscript.docx_builder import build_docx, find_pandoc, postprocess_docx

__version__ = "0.1.0"

__all__ = [
    "editorial_gates",
    "delivery_gate",
    "literature",
    "select_references",
    "fetch_canonical_record",
    "normalize_and_deduplicate_dois",
    "render_bibliography",
    "sanitize_table",
    "round_numeric",
    "author_voice_gate",
    "journal_profile_audit",
    "manuscript_depth_gate",
    "citation_coverage_gate",
    "docx_figure_placement_gate",
    "run_delivery_gate",
    "validate_ref_verify_report",
    "governance_mode_gate",
    "audit_figure_table_contract",
    "inject_dynamic_si_counts",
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
    "html_markup_leak_gate",
    "docx_heading_structure_gate",
    "build_docx",
    "postprocess_docx",
    "find_pandoc",
]
