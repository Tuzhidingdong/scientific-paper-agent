# Third-Party Scientific Data Tool Audit

**Audit date:** 2026-11-07  
**Scope:** tools considered for SMAF's local scientific-data ingestion and analysis layer.  
**Policy:** reuse or wrap a suitable maintained tool before building a new parser. This audit is a dated snapshot, not a permanent compatibility guarantee.

## Decisions at a glance

| Area | Preferred first route | Secondary / specialist route | SMAF status |
|---|---|---|---|
| General instrument files | [OpenReadout](https://github.com/openreadout/openreadout) CLI | Format-specific reader only when necessary | Recommended integration; not installed or sample-validated by SMAF |
| Origin .opj / .opju without Origin | [Quantized](https://github.com/pquarterman17/quantized) clean-room reader | Request open interchange export from the data owner | Candidate; must pass local corpus checks |
| XRD | OpenReadout | [FAIRmat readers-xrd](https://github.com/FAIRmat-NFDI/readers-xrd) as fallback/reference | Candidate integrations |
| XANES / XAFS | [Larch](https://github.com/xraypy/xraylarch) | XDI / text / HDF5 readers appropriate to beamline | Specialist route; sample validation required |
| Raman processing | [RamanSPy](https://pypi.org/project/ramanspy/) | [pynxtools-raman](https://fairmat-nfdi.github.io/pynxtools-raman/) for its documented WITec/ROD scope | Optional; not a universal raw-file reader |
| NeXus / FAIR interchange | [pynxtools](https://fairmat-nfdi.github.io/pynxtools/) and NeXus application definitions | HDF5/xarray/CSV/Parquet according to data shape | Future interoperability layer, not a mandatory dependency |

## Tool findings

### 1. OpenReadout — preferred generic instrument-file reader

- Repository: https://github.com/openreadout/openreadout
- Documentation: https://openreadout.github.io/openreadout/
- Snapshot: documentation changelog describes 0.2.0 (2026-10-07); the formats page currently lists 132 formats.
- License: MIT OR Apache-2.0 (verify notices for the installed release).
- Interfaces: Windows CLI, Python package, R package, and MCP server.
- Windows installation documented by the project: PowerShell installer; release archives are also provided. Verify release checksums before use.
- Why selected: local/offline processing; structured JSON; batch processing; read-only input policy; preview/export functions; per-file assurance and explicit exit codes; no model is needed for deterministic reads.
- Use in SMAF: call the CLI first from OpenCode subprocesses. Do not add a second MCP orchestration layer unless a concrete runtime benefit is demonstrated.
- Important controls:
  - record installed version using openreadout --version;
  - capture openreadout self formats --json in the environment audit;
  - inspect data.assurance.level, reasons, undecoded, assumed, inferred, and calibrations;
  - use --strict for high-consequence extraction where refusing uncertain values is preferable to silently accepting them;
  - use check before relying on extracted values;
  - retain the original file and export to a new path.
- Known scope examples:
  - Bruker OPUS, Thermo OMNIC, WITec, Renishaw, JCAMP-DX, SPC, XRDML, Bruker RAW1.01/RAW4.00, BRML, Rigaku RAS/RASX are listed in its format documentation.
  - The format documentation lists limitations, including unsupported legacy Bruker RAW variants and XRD area-detector frames. Some WITec and other vendor variants have scoped or partial coverage.
  - OpenReadout does not currently provide a general XANES/Athena project reader.
- SMAF status: recommended integration, but no user instrument files have yet been validated by SMAF.

Official references:
- Install: https://openreadout.github.io/openreadout/getting-started/install.html
- Formats: https://openreadout.github.io/openreadout/formats.html
- Assurance: https://openreadout.github.io/openreadout/reference/assurance.html
- MCP: https://openreadout.github.io/openreadout/reference/commands/mcp.html
- Changelog: https://openreadout.github.io/openreadout/project/changelog.html

### 2. Quantized — Origin projects without installing Origin

- Repository: https://github.com/pquarterman17/quantized
- Package: https://pypi.org/project/quantized-lab/
- Audited release snapshot: 0.33.0, published 2026-11-01.
- License: Apache-2.0.
- Python requirement in the audited package metadata: Python >=3.11.
- Relevant capability: clean-room readers for Origin .opj / .opju; Origin COM bridge is a separate optional feature and must not be used by SMAF.
- Why selected: it provides a possible route to recover worksheet data without Origin installed.
- Risks and limits:
  - it is a fast-moving application, not a narrowly scoped parser library;
  - project/figure restoration fidelity and worksheet extraction are different requirements;
  - the upstream format notes describe best-effort/loss-aware areas and known omissions;
  - SMAF has not tested it against the user's Origin files.
- SMAF integration policy: treat it as an optional, isolated adapter. First validate numeric columns, X/Y designations, labels, units, sample identity and figure-to-column bindings against trusted exported reference data. Do not claim that editable Origin graph projects can be perfectly reconstructed.
- Runtime isolation: because it requires Python >=3.11 while SMAF core supports Python >=3.11, use a separate environment or subprocess adapter rather than raising SMAF's minimum Python version.
- Do not install Origin and do not enable the optional COM feature.

References:
- Repository and format notes: https://github.com/pquarterman17/quantized
- Origin format notes: https://github.com/pquarterman17/quantized/blob/main/docs/origin_project_format.md
- Package metadata: https://pypi.org/project/quantized-lab/0.33.0/

### 3. FAIRmat readers-xrd — XRD fallback and independent cross-check

- Repository: https://github.com/FAIRmat-NFDI/readers-xrd
- License: Apache-2.0.
- Formats documented: PANalytical XRDML, Rigaku RASX, Bruker BRML, and Bruker/Siemens RAW v4.
- Bruker RAW support is scoped to single-axis theta-2theta powder scans; multi-axis scans are not validated.
- Why selected: focused, small XRD reader package that can act as a fallback or independent comparator when OpenReadout returns a limited/uncertain result.
- SMAF policy: do not parse the same entire dataset twice by default. Use it for fallback, comparison, or sample validation only when the format/assurance warrants it.

Reference: https://github.com/FAIRmat-NFDI/readers-xrd

### 4. Larch — XANES/XAFS specialist

- Repository: https://github.com/xraypy/xraylarch
- License: MIT.
- Scope: X-ray absorption and fluorescence spectroscopy, including XANES/EXAFS; Python library and applications.
- Athena project limitation: the documented reader extracts μ(E), but does not read χ(k) from Athena project files; Artemis projects are not supported.
- SMAF policy: use Larch for supported XDI/Athena/XAFS data, but preserve source data and processing flags. Verify whether pre-edge/background/FFT operations were applied before treating an output as raw or processed.
- Beamline-specific HDF5/SPEC/BLISS inputs may require corresponding Larch readers or beamline export metadata; do not assume every HDF5 file is an XAS dataset.

References:
- https://xraypy.github.io/xraylarch/
- https://millenia.cars.aps.anl.gov/xraylarch/doc/data.html

### 5. RamanSPy — optional Raman processing toolkit, not the default parser

- Package: https://pypi.org/project/ramanspy/
- Audited release snapshot: 0.2.10 (2024-06-01), BSD-3-Clause.
- Capabilities include a common spectral object, data loaders, preprocessing pipelines, analysis and visualization. Its published example uses the WITec loader.
- Maintenance caveat: the audited PyPI release is old relative to this audit date. Re-check release activity, dependency health, and loader compatibility before adopting it.
- SMAF policy: optional post-ingestion processing candidate only. OpenReadout or a vendor-neutral reader should first establish the actual raw data and metadata. Do not route every Raman file through RamanSPy merely because it is a Raman spectrum.

References:
- https://pypi.org/project/ramanspy/
- https://ramanspy.readthedocs.io/

### 6. FAIRmat pynxtools / NeXus — future interoperability layer

- Documentation: https://fairmat-nfdi.github.io/pynxtools/
- Purpose: map instrument and ELN data into NeXus-compliant HDF5 structures and validate/normalize interoperable scientific datasets.
- Plugin ecosystem includes XRD and Raman readers. The documented pynxtools-raman scope currently includes WITec Alpha text exports with ELN metadata and Raman Open Database files; it is not a universal vendor-format reader.
- SMAF policy: adopt NeXus application definitions where they genuinely fit, but do not make the whole pynxtools stack mandatory for first ingestion. Keep source files and SMAF provenance records even after conversion.

References:
- https://fairmat-nfdi.github.io/pynxtools/
- https://fairmat-nfdi.github.io/pynxtools/reference/plugins.html
- https://fairmat-nfdi.github.io/pynxtools-raman/

## Reuse decision policy

Before implementing a new parser or analysis routine:

1. Search official vendor documentation, GitHub, PyPI and domain-specific tool registries.
2. Record at least one candidate and compare maintenance, license, format/version scope, tests, known gaps, and offline/local behavior.
3. Prefer REUSE (direct use), then WRAP (thin SMAF adapter), then EXTEND (contribute or add a narrow adapter), and only then BUILD.
4. Keep each third-party tool optional until a real sample fixture passes.
5. Never bundle a library with an incompatible license or copy its code without license review.
6. Pin versions in a reproducible environment lock when the integration becomes active.
7. Re-audit this document before upgrading tools and at least once per release cycle.

## What this audit does not claim

- No external tool has been installed in the user's computer by this change.
- No Origin, FTIR, Raman, XRD or XANES file from the user has yet been tested.
- Listing a file extension is not proof that a particular instrument/software version is supported.
- A successful parse does not establish scientific correctness; sample-specific metadata and independent comparisons remain necessary.
