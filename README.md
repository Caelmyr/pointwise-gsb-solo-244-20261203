# BondCanvas

Read an ordinary paper molecule image beside an explicit, editable manual atom/bond graph. Native pixel evidence remains attached to the original while drawing positions move independently. The two included PNG drawings are original synthetic teaching images, not laboratory observations.

## Start and use

Run `./start.sh`, then open http://127.0.0.1:20647. Compose uses the dedicated `bondcanvas-247_structure-library` volume. Stop with `docker compose down`; omit `-v` to retain originals, revisions and saved findings. Offline: `docker build --network none -t bondcanvas:247 .` then `docker compose up -d --wait --no-build`.

Click **Open paper examples**, open an editable structure, choose **Whole manual structure review**, then **Measure graph**. Lactic Source reports C3H6O3 (6 atoms/5 bonds); Asymmetric Triol Source reports C7H8O3 (10 atoms/10 bonds, one independent ring). Click the original to nominate an atom anchor. Add/update atoms and bond marks in the editors. Selecting a drawing atom shows its separate original point. Check atoms for a literal subgraph query. The comparison selector supplies a second explicit graph.

**Save finding** freezes original, complete graph, parameters, report and numeric planes. Reopen a finding, then **Reproduce originals + graph**. Use **Make editable copy** or open an editable structure to edit again. A later edit never overwrites a finding. History restores an old graph as a new revision. Concurrent outdated edits receive HTTP 409.

**Files and ordinary checks** exposes atom/bond CSV, limited MOL, source PDF, original anchor cards, readable original/graph packet, and editable project export/restore. Restore creates a separate workspace. Finding exchange retains immutable reports; editable project retains current graphs/originals, without old revision history.

## Short source navigation

| Page action | HTTP entry in `bondcanvas/web.py` | Core module | Save / reopen |
|---|---|---|---|
| Original import/click | workspace `/captures`, capture `/point` | `frame.py` oriented RGB/support; `source_inspection.py` native pixels | `store.py` exact original/support bytes and hashes |
| Atom/bond edits, rotation | diagram `/edit` | `model.py` fields; `diagrams.py` edits; `geometry.py` proper 2D transform | `diagrams.py` current graph and append-only revisions |
| Measure / Save finding | diagram `/measure`, `/results` | `operations.py` short dispatcher: `chemistry.py` valence/formula; `topology.py` rings/path; `matching.py` query; `geometry.py` drawing; `source_inspection.py` traces | `snapshot_parameters()` freezes complete graph; `store.py` report/planes; `operations.reproduce()` recomputes |
| Diagram / source overlay | diagram `/image`, `/svg`, `/source-overlay` | `render.py` common literal bond primitives | result `/diagram` uses frozen graph |
| Native/table/MOL import | workspace `/import-graph`, `/import-tables`, `/import-mol` | `graphio.py`, `molfile.py` | Separate editable graph |
| Editable project ZIP | workspace `/editable-package`, `/api/editable-package/check`, `/restore` | `project_archive.py` byte/source validation | Separate workspace, fresh identities |

Other ordinary APIs: diagram `/audit`, `/inventory`, `/drawing-metrics`, `/revision-integrity`, `/compare-revision`; `/transaction-preview` and `/transaction` for atomic explicit table edits; `/select-marks`, `/expand-selection`, `/pixel-distances`. Corresponding descriptive modules perform the work; batch edits use `transactions.py` and mark selection uses `selection.py`. These act on declared marks, not inferred chemistry.

## Data contract and limits

Images: PNG/JPEG/TIFF/WebP, one frame, minimum 8×8, maximum dimension 1024 and 750,000 pixels; 18 MiB per original/support. EXIF orientation applies to decoded pixels; retained bytes remain exact. Optional independent mask: same oriented shape, zero unobserved. Source coordinates are decoded original pixels, x right/y down. Ordinary 8-bit RGB/gray examples require no private image encoding.

Native `.bcg`: finite UTF-8 JSON, schema `bondcanvas-graph-1`, `[height,width]`, original SHA-256, synthetic declaration, atoms/bonds. Atom fields: declared element/charge, optional isotope/attached H, editable `xy`, separate optional original `source`, optional original label box, display label, provenance role. Bond fields: endpoints, order 1/2/3, plain/wedge/hashed/wavy style and optional source trace. Narrow wedge/hashed end is endpoint `a`. Limits: 120 atoms/180 bonds per graph, 40 graphs/workspace, 240 revisions/graph; native JSON 768 KiB; editable ZIP 60 MiB and 12 current graphs. CSV headers must match exports. Tables preserve atom/bond fields; title is supplied separately and graph-level notes describe the import.

V2000 subset: declared 2D supported elements, order 1/2/3, M CHG/M ISO, literal up/down/either glyphs. Imported MOL atoms are user-drawn without invented original anchors. Rejects aromatic/query/dative bonds, radicals, V3000, 3D and legacy isotope offsets. MOL fitting changes drawing coordinates and does not assign stereo identity. Use native JSON for full source-linked graph preservation.

Supported elements: H B C N O F Si P S Cl Br I, plus unresolved `?`. Elementary supported valence states infer attached H only when unambiguous; unknown/invalid states are reported. Formula equality does not establish structure identity. Rings form a fundamental cycle basis, not aromatic perception/SSSR. Literal query uses explicit labels/orders and bounded injective maps, reporting incomplete search honestly.

The normal product does not perform OCR, CIP R/S or E/Z assignment, reaction mapping, synthesis planning, conformer generation, automatic graph completion, or chemical safety analysis. Wedge glyphs remain manual evidence. Readable packets verify byte/graph/table agreement; passing does not certify chemical transcription truth.

## Formal Python runtime without network

Verified Python **3.11.2** in `adminfather/benzhi-claude-code2:20261110`, with pinned CPython 3.11 wheels. Its interpreter has no pip. Run `python3 scripts/offline_env.py <script.py>` to expand `.wheelhouse` into temporary storage and run that script with source on PYTHONPATH. Minimal real-data script:

```python
from bondcanvas.demo import load_demo
from bondcanvas.model import Graph
from bondcanvas.chemistry import formula_for
frames, raw = load_demo()
graph = Graph.read(raw[0], frames[0])
print(formula_for(graph))
```

This loads actual ordinary PNG assets and short manual JSON. `requirements.lock` pins dependencies; no RDKit or hidden service is required. Formal runtime and container replacement receipts are delivered beside this normal source root.
