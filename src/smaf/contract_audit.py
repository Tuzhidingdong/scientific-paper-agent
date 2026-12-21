"""Read-only figure/table contract audit against manuscript and SI text."""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path
from typing import Any, Mapping

_COLOURS = {"red","blue","green","yellow","orange","purple","violet","black","white","gray","grey","cyan","magenta","pink","brown","teal","navy","gold","olive","maroon"}

def _normal(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()

def _figure_number(figure: Mapping[str, Any]) -> str:
    raw = figure.get("number", figure.get("id", figure.get("figure", "")))
    match = re.search(r"(S?\d+[A-Za-z]?)", str(raw))
    return match.group(1) if match else str(raw)

def _caption_for(figure: Mapping[str, Any], manuscript_text: str, si_text: str) -> str:
    number = re.escape(_figure_number(figure))
    source = manuscript_text + "\n" + si_text
    pattern = re.compile(r"(?ims)^\s*(?:Figure|Fig\.?)\s*" + number + r"\s*[:.]\s*(.*?)(?=^\s*(?:Figure|Fig\.?)\s*S?\d+|\Z)")
    match = pattern.search(source)
    return match.group(1).strip() if match else str(figure.get("caption") or "")

def _expected_panels(value: Any) -> set[str]:
    result = set()
    for item in value or []:
        if isinstance(item, Mapping):
            item = item.get("letter") or item.get("id") or item.get("panel")
        found = re.search(r"[A-Za-z]", str(item))
        if found: result.add(found.group(0).lower())
    return result

def _caption_panels(caption: str) -> set[str]:
    pattern = re.compile(r"\(\s*([A-Za-z])\s*\)|\bpanels?\s+([A-Za-z])\b")
    return {next(group for group in match.groups() if group).lower() for match in pattern.finditer(caption)}

def _caption_colours(caption: str) -> set[str]:
    entity_text = re.split(r"Atom\s+colors?\s*:", caption, maxsplit=1, flags=re.I)[0]
    return set(re.findall(r"[a-z]+", entity_text.casefold())) & _COLOURS

def _extract_count(text: str, kind: str) -> int | None:
    if kind == "figure": label = r"figures?"
    elif kind == "table": label = r"tables?"
    else: label = None
    pattern = (re.compile(r"\b" + label + r"\s+S(\d+)\s*(?:-|–|—|to)\s*S?(\d+)\b", re.I)
               if label else re.compile(r"\[\s*S(\d+)\s*(?:-|–|—|to)\s*S?(\d+)\s*\]", re.I))
    matches = list(pattern.finditer(text))
    if not matches: return None
    starts, ends = [int(m.group(1)) for m in matches], [int(m.group(2)) for m in matches]
    return -1 if any(x != 1 for x in starts) else max(ends)

def audit_figure_table_contract(contract: Mapping[str, Any], *, manuscript_text: str, si_text: str = "") -> dict[str, Any]:
    """Validate preflight, caption semantics and SI counts without modifying inputs."""
    findings = []
    figures = contract.get("figures") or []
    for figure in figures:
        if not isinstance(figure, Mapping):
            findings.append({"code":"INVALID_FIGURE_RECORD"}); continue
        fid = _figure_number(figure)
        if figure.get("preflight_passed") is not True:
            findings.append({"code":"FIGURE_PREFLIGHT_NOT_PASSED","figure":fid})
        if not re.fullmatch(r"[0-9a-fA-F]{64}", str(figure.get("preflight_sha256") or "")):
            findings.append({"code":"INVALID_PREFLIGHT_SHA256","figure":fid})
        caption = _caption_for(figure, manuscript_text, si_text)
        if not caption:
            findings.append({"code":"FIGURE_CAPTION_MISSING","figure":fid}); continue
        expected_panels = _expected_panels(figure.get("panels"))
        actual_panels = _caption_panels(caption)
        if expected_panels != actual_panels:
            findings.append({"code":"PANEL_LETTERS_MISMATCH","figure":fid,"expected":sorted(expected_panels),"actual":sorted(actual_panels)})
        expected_colours = {str(x).strip().casefold() for x in (figure.get("entity_colors") or {}).values() if str(x).strip()}
        actual_colours = _caption_colours(caption)
        if expected_colours != actual_colours:
            findings.append({"code":"ENTITY_COLOURS_MISMATCH","figure":fid,"expected":sorted(expected_colours),"actual":sorted(actual_colours)})
        if figure.get("atom_color_key"):
            atom_matches = list(re.finditer(r"Atom\s+colors?\s*:", caption, re.I))
            if not atom_matches:
                findings.append({"code":"ATOM_COLOR_KEY_MISSING","figure":fid})
            else:
                target = str(figure.get("atom_legend_panel") or "").strip().lower()
                marker = re.compile(r"\(\s*([A-Za-z])\s*\)|\bpanel\s+([A-Za-z])\b", re.I)
                for atom in atom_matches:
                    prior = list(marker.finditer(caption[:atom.start()]))
                    actual = next((g for g in prior[-1].groups() if g), "").lower() if prior else ""
                    if target and (actual != target or target not in _expected_panels(figure.get("panels"))):
                        findings.append({"code":"ATOM_LEGEND_PANEL_MISMATCH","figure":fid,"expected":target,"actual":actual or None})
                        break
                    atom_text = caption[atom.end():]
                    next_panel = marker.search(atom_text)
                    if next_panel:
                        atom_text = atom_text[:next_panel.start()]
                    atom_key = figure.get("atom_color_key")
                    if isinstance(atom_key, Mapping):
                        missing_tokens = []
                        expected_atom_colours = set()
                        for atom_name, colour in atom_key.items():
                            for token in (str(atom_name).strip(), str(colour).strip()):
                                if token and not re.search(r"(?<!\w)" + re.escape(token) + r"(?!\w)", atom_text, re.I):
                                    missing_tokens.append(token)
                            if str(colour).strip().casefold() in _COLOURS:
                                expected_atom_colours.add(str(colour).strip().casefold())
                        actual_atom_colours = set(re.findall(r"[a-z]+", atom_text.casefold())) & _COLOURS
                        if missing_tokens or expected_atom_colours != actual_atom_colours:
                            findings.append({
                                "code":"ATOM_COLOR_KEY_MISMATCH","figure":fid,
                                "missing_tokens":missing_tokens,
                                "expected_colours":sorted(expected_atom_colours),
                                "actual_colours":sorted(actual_atom_colours),
                            })
                            break
                    elif isinstance(atom_key, list):
                        missing_tokens = [
                            str(token) for token in atom_key
                            if not re.search(r"(?<!\w)" + re.escape(str(token)) + r"(?!\w)", atom_text, re.I)
                        ]
                        if missing_tokens:
                            findings.append({"code":"ATOM_COLOR_KEY_MISMATCH","figure":fid,"missing_tokens":missing_tokens})
                            break
        coordinate = str(figure.get("coordinate_system") or "").strip()
        if coordinate and _normal(coordinate) not in _normal(caption):
            findings.append({"code":"COORDINATE_SYSTEM_MISMATCH","figure":fid,"expected":coordinate})
        for value in figure.get("displayed_values") or []:
            literal = str(value).strip()
            if literal and literal not in caption:
                findings.append({"code":"DISPLAYED_VALUE_MISSING","figure":fid,"value":literal})
    counts = contract.get("counts") or {}
    combined = manuscript_text + "\n" + si_text
    for key, kind in (("si_figures","figure"),("si_tables","table"),("si_references","reference")):
        if key not in counts:
            findings.append({"code":"CONTRACT_COUNT_MISSING","count":key}); continue
        actual = _extract_count(combined, kind)
        if actual is None and int(counts[key]) == 0:
            actual = 0
        if actual != int(counts[key]):
            findings.append({"code":"SI_COUNT_MISMATCH","count":key,"expected":int(counts[key]),"actual":actual})
    return {"status":"FAIL" if findings else "PASS","figure_count":len(figures),"table_count":len(contract.get("tables") or []),"counts":dict(counts),"findings":findings}

def inject_dynamic_si_counts(markdown: str, counts: Mapping[str, Any]) -> str:
    """Replace SI range tokens with ranges calculated from contract counts."""
    f,t,r = int(counts.get("si_figures",0)),int(counts.get("si_tables",0)),int(counts.get("si_references",0))
    replacements = {
        "{{SI_FIG_RANGE}}": f"S1–S{f}" if f else "None",
        "{{SI_TABLE_RANGE}}": f"S1–S{t}" if t else "None",
        "{{SI_REF_RANGE}}": f"[S1–S{r}]" if r else "None",
    }
    output = str(markdown)
    for token, value in replacements.items(): output = output.replace(token, value)
    return output

def _safe_print(value: Any) -> None:
    ascii_only = (sys.stdout.encoding or "").lower() not in {"utf-8","utf8"}
    try: sys.stdout.write(json.dumps(value,ensure_ascii=ascii_only,indent=2,sort_keys=True)+"\n")
    except UnicodeEncodeError: sys.stdout.write(json.dumps(value,ensure_ascii=True,indent=2,sort_keys=True)+"\n")

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only figure/table contract audit")
    parser.add_argument("contract"); parser.add_argument("manuscript")
    parser.add_argument("--si",default=""); parser.add_argument("--output",default="")
    args = parser.parse_args(argv)
    try:
        contract = json.loads(Path(args.contract).read_text(encoding="utf-8"))
        manuscript = Path(args.manuscript).read_text(encoding="utf-8")
        si = Path(args.si).read_text(encoding="utf-8") if args.si else ""
        report = audit_figure_table_contract(contract,manuscript_text=manuscript,si_text=si)
        rendered = json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True)
        if args.output: Path(args.output).write_text(rendered+"\n",encoding="utf-8")
        else: _safe_print(report)
        return 0 if report["status"]=="PASS" else 1
    except Exception as exc:
        _safe_print({"status":"FAIL","error":str(exc)}); return 1
