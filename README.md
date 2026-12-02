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

## Wedge bond proofing entry (楔键校样)

The **Wedge proof · 楔键校样** panel in the Editable label and bond geometry area (`static/index.html` + `static/wedge.js`, backend `bondcanvas/wedgeproof.py`, routes under `/api/wedge-proof/`) is a reusable proofing workbench for same-format paper stereo packs (a `work-card.json` plus native BCG graphs, original PNG photos and paired `-support.png` masks). It supports the closed loop **open plate 开版 → plan/save master 存版 → receive and read returned papers 收回纸样**:

- Open the bundled practice pack (`data/stereo-paper-inputs`, resolved by `BONDCANVAS_WEDGE_INPUTS`, CWD or the source tree) or upload a same-format pack ZIP.
- For each identity-card center choose exactly one incident single bond, the narrow end (the center) and solid `wedge` / `hashed`; one mark per center and one narrow end per bond are validated, and atoms, bond orders and paper coordinates are never moved.
- `separation_check()` rasterises the actual stroke widths with the normal wedge/hash primitives and applies the work-card rule at scale 1 (`minimum_separation_px` 2.0) and at the classroom scale 0.5 (Lanczos resample + dark threshold 128, `minimum_separation_px` 3.0), measuring minimum dark-pixel-centre distance between pairs of strokes with no shared chemical atom and flagging merged components; label ink is clipped/cut and fiducial ink excluded.
- `read_center_stereo()` reads R/S from the full drawn geometry under one documented parity convention (X-right/Y-up/Z-toward-viewer, wedge depth signs, tetrahedral H completion, determinant sign calibrated on the pack identity card) with a steering-wheel cross-check. The core product still does not claim CIP; this is explicit teaching proof evidence.
- Returned papers are read through the card cue template on **both** the original photo and the independent support (`read_return_cue`): ink-control/gap-test points distinguish solid bodies from hash gaps; blank or non-covering overlays are recorded as mask-missed points pending evidence. `compare_return_to_master()` registers `same_substance` only when paper proves the same chirality, lists a clearly evidenced other combo separately (whole-mirror or single-center inversion), and leaves mixed/insufficient evidence as `candidate_pending`.
- `WedgeLedger` persists packs, the chosen master (graph + full reports + sheet PNGs + linked immutable BondCanvas `wedge-proof` finding) and per-return origin/evidence/conclusion records with recompute history under `<data>/wedge-proof/`; `/api/wedge-proof/records`, `/masters/<id>`, `/returns/<id>` and `/returns/<id>/recompute` reopen and recompute. The master is also saved through the normal `/api/diagrams/<id>/results` path as operation `wedge-proof`, so **Reproduce originals + graph** replays it exactly.

The exercised plate-11 pack chooses master `a1:b2:wedge|a3:b3:wedge` (O1 `a1–a3` narrow `a1` solid retained verbatim; the protected O2 `a3–a5` solid cannot survive the half-size 3 px rule at the b0/b4 apex pair, 2.236 px vs required 3.0, so `a3` is re-expressed on `b3` to NH2 as a solid wedge, reading back `a1=S, a3=R`; chosen half-size narrowest gap is 4.0 px). The four returns read: return-21 `(S,R)` same substance (photo-only, blank masks), return-34 `(S,S)` single a3 inversion listed separately, return-47 `(R,S)` whole mirror listed separately, return-57 `(S,R)` same substance with the a3 solid independently corroborated by its support mask. A repeatable execution and HTTP self-test live in the working scripts `wedge-work/scripts/run_exercise.py` and `wedge-work/scripts/selftest_web.py` (the latter uses a temporary data root).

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
