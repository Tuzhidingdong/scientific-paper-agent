"""Preparation and registration of immutable bibliographic reference records.

This validates structural citation traceability only. DOI resolution, source
authenticity and whether a source supports a scientific claim remain separate
author/external-review responsibilities.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from smaf.project.records import (
    ManuscriptRecordError, ManuscriptRecordRegistry, _docx_paragraph_records,
    _file_metadata, _now, _reference_bookmark_name, _validate_record,
)


def prepare_reference_records(project_root: str | Path, content_package_path: str | Path,
                              docx_path: str | Path, *, content: dict[str, Any]) -> list[dict[str, Any]]:
    """Build schema-validated Reference records from a package and composed DOCX."""
    root = Path(project_root).expanduser().resolve()
    package_path = Path(content_package_path).expanduser().resolve(strict=True)
    document_path = Path(docx_path).expanduser().resolve(strict=True)
    package_meta = _file_metadata(root, package_path, label="reference content package")
    docx_meta = _file_metadata(root, document_path, label="reference DOCX")
    refs, passages = content.get("references", []), content.get("passage_bindings", [])
    if not isinstance(refs,list) or not isinstance(passages,list):
        raise ManuscriptRecordError("references and passage_bindings must be arrays")
    used = {r for b in passages if isinstance(b,dict) for r in b.get("citation_ids",[])}
    declared = {x.get("reference_id") for x in refs if isinstance(x,dict)}
    if used != declared:
        raise ManuscriptRecordError(f"references must match every and only reference IDs used by passage_bindings; missing={sorted(used-declared)}, unused={sorted(declared-used)}")
    if not refs:
        return []
    components=content.get("document",{}).get("components",[])
    ref_component=next((p for p in components if p.get("slot")=="references"),None)
    paragraphs=ref_component.get("paragraphs",[]) if ref_component else []
    if not isinstance(paragraphs,list) or not paragraphs:
        raise ManuscriptRecordError("references require a populated document.components slot named 'references'")
    docx_paragraphs=_docx_paragraph_records(document_path)
    seen_ids:set[str]=set(); seen_keys:set[str]=set(); seen_indices:set[int]=set()
    records=[]
    for item in refs:
        if not isinstance(item,dict): raise ManuscriptRecordError("reference binding must be an object")
        rid,key=item.get("reference_id"),item.get("citation_key")
        if not isinstance(rid,str) or not re.fullmatch(r"REF-[A-Za-z0-9_]{1,24}",rid): raise ManuscriptRecordError("invalid REF reference_id")
        if rid in seen_ids: raise ManuscriptRecordError(f"duplicate reference_id: {rid}")
        seen_ids.add(rid)
        if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}",key): raise ManuscriptRecordError(f"invalid citation_key: {rid}")
        if key.casefold() in seen_keys: raise ManuscriptRecordError(f"duplicate citation_key: {key}")
        seen_keys.add(key.casefold())
        idx=item.get("bibliography_paragraph_index")
        if not isinstance(idx,int) or isinstance(idx,bool) or idx<0 or idx>=len(paragraphs): raise ManuscriptRecordError(f"invalid bibliography paragraph index: {rid}")
        if idx in seen_indices or paragraphs[idx]!=item.get("bibliography_text"): raise ManuscriptRecordError(f"bibliography text/index mismatch: {rid}")
        seen_indices.add(idx)
        forms=item.get("in_text_forms")
        if not isinstance(forms,list) or not forms or any(not isinstance(x,str) or not x.strip() for x in forms): raise ManuscriptRecordError(f"reference requires non-empty in_text_forms: {rid}")
        citing=[b for b in passages if rid in b.get("citation_ids",[])]
        if not citing: raise ManuscriptRecordError(f"reference is not cited by any manuscript passage: {rid}")
        for binding in citing:
            component=next((p for p in components if p.get("slot")==binding.get("slot")),None)
            paragraph=component["paragraphs"][binding["paragraph_index"]]
            if not any(form in paragraph for form in forms):
                raise ManuscriptRecordError(f"no declared in-text citation form for {rid} in {binding['slot']}[{binding['paragraph_index']}]")
        bookmark=_reference_bookmark_name(rid)
        matches=[(i,p) for i,p in enumerate(docx_paragraphs) if bookmark in p["bookmarks"]]
        if len(matches)!=1 or matches[0][1]["text"]!=item["bibliography_text"]:
            raise ManuscriptRecordError(f"composed DOCX does not contain the exact bound bibliography entry: {rid}")
        record={k:item[k] for k in ("reference_id","citation_key","in_text_forms","source_type","bibliography_text","bibliography_paragraph_index","authors","year","title","container_title","volume","issue","pages","doi","url","verification_status","verification_note") if k in item}
        record.update({"bibliography_sha256":hashlib.sha256(item["bibliography_text"].encode("utf-8")).hexdigest(),
                       "docx_paragraph_index":matches[0][0],"bookmark":bookmark,
                       "content_package":package_meta,"docx_file":docx_meta,"created_at":_now()})
        _validate_record("reference",record); records.append(record)
    if seen_indices!=set(range(len(paragraphs))):
        raise ManuscriptRecordError("every references paragraph must have exactly one Reference record")
    return records


def register_prepared_reference_records(project_root: str | Path, records: list[dict[str, Any]],
                                        *, change_request_id: str) -> list[dict[str, Any]]:
    """Persist prepared Reference records using the append-only registry."""
    registry=ManuscriptRecordRegistry(project_root)
    return [registry.register_reference(r,change_request_id=change_request_id) for r in records]
