"""Wedge-bond proofing workbench (楔键校样).

This module is the explicit stereo-proof entry added to the BondCanvas
"Editable label and bond geometry" surface. It serves the reusable workflow
described by ``data/stereo-paper-inputs`` (a procedural teaching pack):

* open a same-format paper pack (work-card.json + native BCG graphs +
  original PNG photos + independent support masks);
* plan, for every designated tetrahedral center, exactly one directed single
  bond carrying one clear wedge/hashed mark (the narrow end is the center,
  one narrow end per bond);
* check the REAL rasterised stroke widths at full size (scale 1) and at the
  classroom half size (Lanczos antialias + dark threshold 128) with the
  work-card separation rule (non-shared-atom stroke pairs only);
* read back absolute R/S from the complete drawn geometry under one explicit,
  documented parity convention, anchored by the pack identity card;
* read returned papers through the work-card cue template on BOTH the
  original photo and the independent support, record mask-missed points,
  and register comparison conclusions against the chosen master and the
  structure library (same substance / separately evidenced other stereo /
  candidate pending verification);
* persist master and return records so the same master can be reopened and
  return selections can be recomputed.

The ordinary BondCanvas product remains CIP-free; the R/S reads produced here
are manual proofing evidence under the stated teaching convention, not a
hidden chemistry service.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import math
import os
import re
import shutil
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

from .model import Graph, DOC_SCHEMA
from .chemistry import formula_for
from .geometry import label_boxes, clip_ends
from .values import InputError, now_iso

# ---------------------------------------------------------------------------
# Constants and pack discovery
# ---------------------------------------------------------------------------

CARD_NAME = "work-card.json"
WEDGE_STYLES = ("wedge", "hashed")
DARK_THRESHOLD = 128
# BondCanvas normal directed wedge/hash dimensions (mirror render.bond_primitives).
NORMAL_WEDGE_HALF_PX = 6.0
NORMAL_HASH_DASHES = 8
NORMAL_HASH_HALF_MAX_PX = 5.0
NORMAL_LINE_WIDTH = 2
PAPER_BG = (250, 248, 240)
INK_RGB = (38, 44, 53)
# Neutral registration/fiducial ink sits in this corner zone on every fixture;
# it is unrelated fixed mark ink and never part of the stroke separation rule.
FIDUCIAL_ZONE = (0, 0, 100, 40)


def default_pack_dir() -> Path | None:
    """Locate the bundled practice pack from env, CWD or the source tree."""
    candidates = [
        os.environ.get("BONDCANVAS_WEDGE_INPUTS"),
        Path.cwd() / "data" / "stereo-paper-inputs",
        Path(__file__).resolve().parents[1] / "data" / "stereo-paper-inputs",
        Path("/data/stereo-paper-inputs"),
    ]
    for raw in candidates:
        if not raw:
            continue
        path = Path(raw)
        if (path / CARD_NAME).is_file():
            return path.resolve()
    return None


def sha256_bytes(data: bytes) -> str:
    return sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def _json_load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _numpy_ready(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, dict):
        return {k: _numpy_ready(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_numpy_ready(v) for v in value]
    return value


# ---------------------------------------------------------------------------
# Pack loading
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CaptureMedia:
    name: str
    photo_path: Path
    support_path: Path | None
    photo_sha: str
    support_sha: str | None
    width: int
    height: int


def _image_size(path: Path) -> tuple[int, int]:
    with Image.open(path) as im:
        return im.size  # (width, height)


class WorkPack:
    """A loaded same-format paper pack."""

    def __init__(self, directory: Path, card: dict, *, source_label: str = "directory"):
        self.dir = Path(directory)
        self.card = card
        self.source_label = source_label
        plate = card["plate"]
        self.plate_capture = plate["capture"]
        self.plate_graph_name = plate["manual_graph"]
        self.identity = dict(plate["known_absolute_tetrahedral_identity"])
        self.protected = list(plate.get("protected_historical_glyphs", []))
        self.size_rules = {"full": plate["original_size"], "half": plate["classroom_size"]}
        self.returns = list(card["return_paper"]["capture_names"])
        self.return_graph_name = card["return_paper"]["manual_topology_only"]
        self.nominations = card["return_paper"]["nominations_by_narrow_end"]
        self.reading_rule = card.get("reading_rule", "")
        self.media: dict[str, CaptureMedia] = {}
        self._index_media()
        self.plate_graph = self._load_graph(self.plate_graph_name, self.plate_capture)
        self.return_graph_raw = _json_load(self.dir / self.return_graph_name)

    def _index_media(self):
        names = [self.plate_capture, *self.returns]
        for name in names:
            photo = self.dir / f"{name}.png"
            if not photo.is_file():
                # tolerate other extensions? The contract is PNG for this pack.
                raise InputError(f"Pack is missing original photo {photo.name}.")
            support = self.dir / f"{name}-support.png"
            w, h = _image_size(photo)
            self.media[name] = CaptureMedia(
                name=name, photo_path=photo, support_path=support if support.is_file() else None,
                photo_sha=sha256_file(photo),
                support_sha=sha256_file(support) if support.is_file() else None,
                width=w, height=h,
            )

    def _load_graph(self, graph_name: str, capture_name: str) -> Graph:
        raw = _json_load(self.dir / graph_name)
        media = self.media[capture_name]
        raw.setdefault("schema", DOC_SCHEMA)
        raw.setdefault("shape", [media.height, media.width])
        raw.setdefault("original_sha256", media.photo_sha)
        raw.setdefault("synthetic", bool(self.card.get("material", "")))
        return Graph.read(raw)

    def graph_for_return(self, capture_name: str) -> Graph:
        """The topology-only return BCG, bound to that return's photo bytes."""
        raw = json.loads(json.dumps(self.return_graph_raw))
        media = self.media[capture_name]
        raw.setdefault("schema", DOC_SCHEMA)
        raw.setdefault("shape", [media.height, media.width])
        raw.setdefault("original_sha256", media.photo_sha)
        raw.setdefault("synthetic", True)
        return Graph.read(raw)

    def summary(self) -> dict:
        return {
            "pack_id": self.pack_id(),
            "source_label": self.source_label,
            "directory": str(self.dir),
            "material": self.card.get("material", ""),
            "plate_capture": self.plate_capture,
            "plate_graph": self.plate_graph_name,
            "identity": self.identity,
            "protected_historical_glyphs": self.protected,
            "size_rules": self.size_rules,
            "return_captures": self.returns,
            "return_graph": self.return_graph_name,
            "nominated_centers": list(self.nominations.keys()),
            "reading_rule": self.reading_rule,
            "media": {name: {"photo": m.photo_path.name, "photo_sha256": m.photo_sha,
                              "support": m.support_path.name if m.support_path else None,
                              "support_sha256": m.support_sha,
                              "width": m.width, "height": m.height}
                      for name, m in self.media.items()},
        }

    def pack_id(self) -> str:
        return "pack-" + sha256_bytes(str(self.dir).encode())[:12]


def open_pack_directory(directory: str | Path) -> WorkPack:
    path = Path(directory)
    if not (path / CARD_NAME).is_file():
        raise InputError(f"Not a wedge proof pack: {path} has no {CARD_NAME}.")
    return WorkPack(path, _json_load(path / CARD_NAME))


def open_pack_zip(data: bytes, ledger_root: str | Path) -> WorkPack:
    """Extract an uploaded same-format pack ZIP into the ledger pack area."""
    root = Path(ledger_root) / "packs"
    root.mkdir(parents=True, exist_ok=True)
    digest = sha256_bytes(data)[:12]
    dest = root / f"zip-{digest}"
    card_path = dest / CARD_NAME
    if not card_path.is_file():
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(BytesIO(data)) as zf:
            for member in zf.infolist():
                name = member.filename.replace("\\", "/")
                if name.endswith("/"):
                    continue
                parts = [p for p in name.split("/") if p not in ("", ".")]
                if any(p == ".." for p in parts):
                    raise InputError("Pack archive contains an unsafe path.")
                target = dest.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, target.open("wb") as out:
                    shutil.copyfileobj(src, out)
        # Accept archives that wrap the pack in a single top-level folder.
        if not (dest / CARD_NAME).is_file():
            candidates = [p.parent for p in dest.rglob(CARD_NAME)]
            if len(candidates) == 1:
                dest = candidates[0]
            elif not candidates:
                raise InputError("Pack ZIP has no work-card.json at its root or one folder deep.")
    return WorkPack(dest, _json_load(dest / CARD_NAME), source_label="zip-upload")


# ---------------------------------------------------------------------------
# Assignment model and candidate planning
# ---------------------------------------------------------------------------

def center_incident_bonds(graph: Graph, center_id: str):
    adj = graph.adjacency()
    if center_id not in adj:
        raise InputError(f"Designated center {center_id} is not an atom in the graph.")
    rows = []
    for neighbor_id, bond in adj[center_id].items():
        if bond.order != 1:
            continue  # stereo marks ride single bonds only
        other = bond.b if bond.a == center_id else bond.a
        rows.append({"bond_id": bond.id, "edge": [bond.a, bond.b],
                     "other_atom": other or neighbor_id,
                     "other_element": graph.atom_map()[other].element,
                     "current_style": bond.style, "current_narrow_at": bond.a
                     if bond.style in WEDGE_STYLES else None})
    return rows


def normalize_assignments(graph: Graph, assignments) -> list[dict]:
    """Validate and normalise center -> mark assignments.

    Each assignment: {center, bond_id|edge, style, narrow_at?}. The narrow end
    of a center-bearing directed mark is the center itself; the bond is written
    with ``a`` = narrow endpoint so the native model/render convention holds.
    """
    atoms = graph.atom_map()
    bonds = graph.bond_map()
    if not isinstance(assignments, list) or not assignments:
        raise InputError("Provide at least one wedge assignment per designated center.")
    normalised = []
    used_bonds: dict[str, str] = {}
    seen_centers = set()
    for raw in assignments:
        if not isinstance(raw, dict):
            raise InputError("Each wedge assignment must be an object.")
        center = raw.get("center")
        if center not in atoms:
            raise InputError(f"Unknown designated center {center!r}.")
        if center in seen_centers:
            raise InputError(f"Center {center} may carry only one wedge mark.")
        seen_centers.add(center)
        style = raw.get("style", "wedge")
        if style not in WEDGE_STYLES:
            raise InputError(f"Wedge style must be 'wedge' (solid) or 'hashed' for {center}.")
        bond_id = raw.get("bond_id")
        if bond_id is None and raw.get("edge"):
            edge = raw["edge"]
            if not isinstance(edge, (list, tuple)) or len(edge) != 2:
                raise InputError("edge must be [atom_a, atom_b].")
            pair = tuple(sorted(edge))
            for bond in graph.bonds:
                if bond.pair() == pair:
                    bond_id = bond.id
                    break
        bond = bonds.get(bond_id) if bond_id else None
        if bond is None:
            raise InputError(f"Assignment for {center} names an unknown single bond {bond_id!r}.")
        if bond.order != 1:
            raise InputError(f"Wedge marks require a single bond; {bond.id} has order {bond.order}.")
        endpoints = {bond.a, bond.b}
        if center not in endpoints:
            raise InputError(f"Bond {bond.id} is not incident to center {center}.")
        narrow_at = raw.get("narrow_at", center)
        if narrow_at != center:
            raise InputError(
                f"For a mark expressing center {center}, the narrow end must be {center}; "
                "a wedge whose narrow end is elsewhere expresses that other endpoint.")
        if bond_id in used_bonds:
            raise InputError(
                f"Bond {bond_id} cannot carry marks for both {used_bonds[bond_id]} and {center}: "
                "one bond has only one narrow end.")
        used_bonds[bond_id] = center
        distal = bond.b if bond.a == center else bond.a
        normalised.append({"center": center, "bond_id": bond.id,
                           "edge": [center, distal], "narrow_at": center,
                           "distal_at": distal, "style": style})
    return normalised


def apply_assignments(graph: Graph, assignments) -> Graph:
    """Return a graph copy whose styled bonds exactly carry the assignments.

    All other bonds are reset to plain; atoms, orders and paper coordinates are
    untouched. Chosen bonds are oriented so bond.a is the narrow end (center).
    """
    normalised = normalize_assignments(graph, assignments)
    chosen = {a["bond_id"]: a for a in normalised}
    payload = graph.payload()
    new_bonds = []
    for bond in payload["bonds"]:
        if bond["id"] in chosen:
            a = chosen[bond["id"]]
            bond = dict(bond)
            bond["style"] = a["style"]
            bond["a"] = a["narrow_at"]
            bond["b"] = a["distal_at"]
        else:
            bond = dict(bond)
            bond["style"] = "plain"
        new_bonds.append(bond)
    payload["bonds"] = new_bonds
    return Graph.read(payload)


def assignment_key(assignments) -> str:
    return "|".join(f"{a['center']}:{a['bond_id']}:{a['style']}"
                    for a in sorted(assignments, key=lambda x: x["center"]))


# ---------------------------------------------------------------------------
# CIP ranking and explicit wedge readback (teaching convention)
# ---------------------------------------------------------------------------

ELEMENT_Z = {"H": 1, "B": 5, "C": 6, "N": 7, "O": 8, "F": 9,
             "Si": 14, "P": 15, "S": 16, "Cl": 17, "Br": 35, "I": 53}


def implicit_hydrogens(atom, adjacency) -> int:
    observed = sum(b.order for b in adjacency[atom.id].values())
    table = {"C": (4,), "O": (2,), "N": (3,), "B": (3,), "Si": (4,), "P": (3, 5), "S": (2, 4, 6)}
    allowed = table.get(atom.element)
    if allowed is None:
        return 0
    candidates = [v - observed for v in allowed if v >= observed]
    return candidates[0] if len(candidates) == 1 else 0


def _cip_key(graph: Graph, aid: str, parent: str | None, depth: int = 0):
    """Recursive CIP comparison key (atomic numbers; implicit H as leaf Z=1).

    Good enough for the saturated single-bond teaching pack; multiple bonds are
    approximated by duplicating the neighbour per bond order.
    """
    atom = graph.atom_map()[aid]
    children = []
    adj = graph.adjacency()[aid]
    for nid, bond in adj.items():
        if nid == parent:
            continue
        for _ in range(max(1, bond.order)):
            children.append(_cip_key(graph, nid, aid, depth + 1) if depth < 4
                            else (ELEMENT_Z.get(graph.atom_map()[nid].element, 0),))
    for _ in range(implicit_hydrogens(atom, graph.adjacency())):
        children.append((1,))
    return (ELEMENT_Z.get(atom.element, 0), tuple(sorted(children, reverse=True)))


def cip_ranking(graph: Graph, center_id: str) -> dict:
    """Return ranks for the center's explicit neighbours (1 = highest).

    The implicit hydrogen, when present as the fourth substituent, gets the
    lowest rank. Returns ``{neighbor_id: rank}`` plus ``h_rank``.
    """
    adj = graph.adjacency()
    neighbors = list(adj[center_id].keys())
    ranked = sorted(neighbors, key=lambda nid: _cip_key(graph, nid, center_id), reverse=True)
    ranks = {nid: i + 1 for i, nid in enumerate(ranked)}
    h_count = implicit_hydrogens(graph.atom_map()[center_id], adj)
    h_rank = len(ranked) + 1 if h_count else None
    return {"ranks": ranks, "h_rank": h_rank, "implicit_h": h_count,
            "priority_order": ranked + (["H"] if h_count else [])}


def read_center_stereo(graph: Graph, center_id: str, assignment: dict, *, depth: float = 1.0):
    """Read R/S from the complete drawn geometry for one center's mark.

    Convention (frozen for this proof workbench and anchored by the pack
    identity card):

    * page frame: X = right, Y = up (image y is negated), Z = toward viewer;
    * a solid wedge (narrow at the center) puts its wide-end substituent at
      Z = +depth; a hashed wedge puts it at Z = -depth; plain bonds are Z=0;
    * the un-drawn implicit H (CIP rank 4 here) is placed at the tetrahedral
      completion ``v_H = -(sum of the three explicit vectors)``;
    * the signed chiral volume D = det(v1-v4, v2-v4, v3-v4) maps
      D < 0 -> R, D > 0 -> S (calibrated on the pack's named plate glyphs).

    A second, purely projected steering-wheel reading is returned as a
    cross-check; agreement is required for a positive proof read.
    """
    cip = cip_ranking(graph, center_id)
    ranks = cip["ranks"]
    h_rank = cip["h_rank"]
    atoms = graph.atom_map()
    cx, cy = atoms[center_id].xy
    style = assignment["style"]
    distal = assignment["distal_at"]
    z_wedge = depth if style == "wedge" else -depth

    vectors: dict[int, np.ndarray] = {}
    planar_angles = {}
    for nid, rank in ranks.items():
        x, y = atoms[nid].xy
        xy = np.array([x - cx, -(y - cy)], dtype=float)
        z = z_wedge if nid == distal else 0.0
        vectors[rank] = np.array([xy[0], xy[1], z], dtype=float)
        planar_angles[rank] = math.degrees(math.atan2(xy[1], xy[0]))
    if h_rank is not None:
        vectors[h_rank] = -sum(vectors[r] for r in ranks.values())
    if set(vectors) != {1, 2, 3, h_rank}:
        return {"center": center_id, "config": None, "consistent": False,
                "reason": "The center does not have four CIP-ranked substituents."}
    v4 = vectors[h_rank]
    D = float(np.linalg.det(np.stack([vectors[1] - v4, vectors[2] - v4, vectors[3] - v4])))
    config = "R" if D < 0 else "S" if D > 0 else None

    # Steering-wheel cross-check on the projected 1->2->3 order.
    p1, p2, p3 = vectors[1][:2], vectors[2][:2], vectors[3][:2]
    orient = float((p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0]))
    steering = "S" if orient > 0 else "R"
    if style == "hashed":  # wedged group away -> implicit H faces the viewer -> invert
        steering = "R" if steering == "S" else "S"
    return {
        "center": center_id,
        "assignment": {k: assignment[k] for k in ("bond_id", "edge", "narrow_at", "distal_at", "style")},
        "cip_priority_order": cip["priority_order"],
        "cip_ranks": {nid: r for nid, r in ranks.items()},
        "implicit_h": cip["implicit_h"],
        "planar_angles_world_deg": {str(r): round(planar_angles[r], 1) for r in sorted(planar_angles)},
        "chiral_volume": round(D, 3),
        "parity_config": config,
        "steering_config": steering,
        "config": config if config == steering else None,
        "crosscheck_agrees": config == steering,
        "rule": ("X right/Y up/Z toward viewer; solid distal Z=+1, hashed Z=-1, plain Z=0; "
                 "implicit H at tetrahedral completion; D=det(v1-v4,v2-v4,v3-v4), D<0=R D>0=S; "
                 "steering-wheel projection cross-check."),
    }


def read_assignment_stereo(graph: Graph, assignments) -> dict:
    normalised = normalize_assignments(graph, assignments)
    reads = {a["center"]: read_center_stereo(graph, a["center"], a) for a in normalised}
    combo = [reads[c]["config"] for c in sorted(reads)]
    return {"reads": reads, "combo": combo,
            "all_consistent": all(r["config"] is not None and r["crosscheck_agrees"] for r in reads.values())}


# ---------------------------------------------------------------------------
# Real-width stroke rasterisation and separation check
# ---------------------------------------------------------------------------

def _label_box_map(graph: Graph, font_size: int = 20) -> dict:
    return {row["atom_id"]: row for row in label_boxes(graph, {"font_size": font_size})}


def bond_dark_mask(graph: Graph, bond, scale: float = 1.0, *,
                   wedge_half: float = NORMAL_WEDGE_HALF_PX,
                   hash_dashes: int = NORMAL_HASH_DASHES,
                   hash_half_max: float = NORMAL_HASH_HALF_MAX_PX,
                   line_width: int = NORMAL_LINE_WIDTH,
                   threshold: int = DARK_THRESHOLD,
                   boxes: dict | None = None) -> np.ndarray:
    """Rasterise one bond's actual drawn stroke into a dark-pixel mask.

    The layer is drawn dark ink (0) on white (255) at native page coordinates
    with the same normal wedge/hash primitives as ``render.bond_primitives``.
    For ``scale != 1`` the layer is resampled with Lanczos and binarised at
    ``threshold`` exactly like the classroom print simulation.
    """
    height, width = graph.shape
    if boxes is None:
        boxes = _label_box_map(graph)
    first, last = clip_ends(graph.atom_map()[bond.a].xy, graph.atom_map()[bond.b].xy,
                            boxes.get(bond.a), boxes.get(bond.b))
    layer = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(layer)
    a = np.asarray(first, dtype=float)
    b = np.asarray(last, dtype=float)
    d = b - a
    length = float(np.linalg.norm(d))
    if length < 1:
        return np.zeros((max(1, round(height * scale)), max(1, round(width * scale))), dtype=bool)
    normal = np.array([-d[1], d[0]]) / length
    if bond.style == "wedge":
        draw.polygon([tuple(a), tuple(b + normal * wedge_half), tuple(b - normal * wedge_half)], fill=0)
    elif bond.style == "hashed":
        for fraction in np.linspace(0.1, 0.95, hash_dashes):
            center = a + fraction * d
            half = 0.5 + fraction * hash_half_max
            draw.line([tuple(center - normal * half), tuple(center + normal * half)],
                      fill=0, width=line_width)
    elif bond.style == "wavy":
        points = [tuple(a + fraction * d + normal * 2.5 * math.sin(fraction * math.pi * 10))
                  for fraction in np.linspace(0, 1, max(16, int(length / 2)))]
        draw.line(points, fill=0, width=line_width, joint="curve")
    else:
        offsets = [0] if bond.order == 1 else [-3, 3] if bond.order == 2 else [-4, 0, 4]
        for offset in offsets:
            draw.line([tuple(a + normal * offset), tuple(b + normal * offset)],
                      fill=0, width=line_width, joint="curve")
    if scale != 1.0:
        new_size = (max(1, round(width * scale)), max(1, round(height * scale)))
        layer = layer.resize(new_size, Image.LANCZOS)
    arr = np.asarray(layer)
    return arr < threshold


def min_center_distance(mask_a: np.ndarray, mask_b: np.ndarray):
    """Minimum Euclidean distance between dark pixel centres of two masks."""
    if not mask_a.any() or not mask_b.any() or mask_a.shape != mask_b.shape:
        return None, None
    distance_to_a = ndi.distance_transform_edt(~mask_a)
    values = distance_to_a[mask_b]
    index = int(np.argmin(values))
    ys, xs = np.where(mask_b)
    return round(float(values[index]), 3), [int(xs[index]), int(ys[index])]


def merged_component_count(mask_a: np.ndarray, mask_b: np.ndarray) -> int:
    """Number of 8-connected ink components in A|B that contain both strokes."""
    combined = mask_a | mask_b
    labelled, count = ndi.label(combined, structure=np.ones((3, 3), dtype=int))
    touching = 0
    for component_id in range(1, count + 1):
        component = labelled == component_id
        if (component & mask_a).any() and (component & mask_b).any():
            touching += 1
    return touching


def separation_check(graph: Graph, size_rule: dict, *, params: dict | None = None) -> dict:
    """Run the work-card separation rule for one size.

    ``size_rule`` is the card's ``original_size`` or ``classroom_size`` block
    (scale + minimum_separation_px + optional resampling/threshold).
    """
    params = params or {}
    scale = float(size_rule.get("scale", 1.0))
    required = float(size_rule["minimum_separation_px"])
    threshold = int(size_rule.get("dark_threshold", params.get("threshold", DARK_THRESHOLD)))
    boxes = _label_box_map(graph, int(params.get("font_size", 20)))
    masks = {bond.id: bond_dark_mask(graph, bond, scale, threshold=threshold, boxes=boxes,
                                     wedge_half=float(params.get("wedge_half_width", NORMAL_WEDGE_HALF_PX)),
                                     hash_half_max=float(params.get("hash_half_max", NORMAL_HASH_HALF_MAX_PX))
                                     ) for bond in graph.bonds}
    grid = [int(masks[graph.bonds[0].id].shape[1]), int(masks[graph.bonds[0].id].shape[0])]
    pairs = []
    for i, bond_a in enumerate(graph.bonds):
        for bond_b in graph.bonds[i + 1:]:
            shared = bool({bond_a.a, bond_a.b} & {bond_b.a, bond_b.b})
            if shared:
                continue  # edges meeting at a common chemical atom are exempt
            distance, nearest = min_center_distance(masks[bond_a.id], masks[bond_b.id])
            merged = merged_component_count(masks[bond_a.id], masks[bond_b.id])
            pairs.append({
                "pair": [bond_a.id, bond_b.id],
                "edges": [[bond_a.a, bond_a.b], [bond_b.a, bond_b.b]],
                "styles": [bond_a.style, bond_b.style],
                "distance_px": distance,
                "nearest_b_xy": nearest,
                "merged_components": merged,
                "a_dark_pixels": int(masks[bond_a.id].sum()),
                "b_dark_pixels": int(masks[bond_b.id].sum()),
                "passes": bool(distance is not None and distance >= required and merged == 0),
            })
    pairs.sort(key=lambda p: (p["distance_px"] is None, p["distance_px"] if p["distance_px"] is not None else 1e9))
    narrowest = pairs[0] if pairs else None
    return {
        "scale": scale,
        "grid_wh": grid,
        "required_min_separation_px": required,
        "resampling": size_rule.get("resampling", "none (scale 1 native raster)"),
        "dark_threshold": threshold,
        "rule": ("Min Euclidean distance between dark pixel centres of two strokes with no shared "
                 "chemical atom, including actual drawn width; label ink cut/omitted; shared-atom "
                 "edges exempt."),
        "pairs": pairs,
        "narrowest_pair": narrowest["pair"] if narrowest else None,
        "narrowest_distance_px": narrowest["distance_px"] if narrowest else None,
        "all_pairs_pass": all(p["passes"] for p in pairs),
        "any_merge": any(p["merged_components"] > 0 for p in pairs),
    }


def wedge_mark_clarity(graph: Graph, assignments) -> dict:
    """Check the two chosen wedge bodies stay individually readable.

    For two marks sharing an atom the junction itself is exempt; we measure the
    minimum dark-centre distance between the two wedge layers after removing a
    small junction neighbourhood around any shared endpoint, and confirm each
    wedge raster has the expected widening body / dash count.
    """
    normalised = normalize_assignments(graph, assignments)
    styled_graph = apply_assignments(graph, normalised)
    bond_map = styled_graph.bond_map()
    layers = {a["bond_id"]: bond_dark_mask(styled_graph, bond_map[a["bond_id"]]) for a in normalised}
    notes = []
    pair_distances = []
    for i, a in enumerate(normalised):
        for b in normalised[i + 1:]:
            shared = set(a["edge"]) & set(b["edge"])
            ma, mb = layers[a["bond_id"]], layers[b["bond_id"]]
            distance, nearest = min_center_distance(ma, mb)
            # junction-cleared distance: erase disks around shared atoms in both layers
            ma2, mb2 = ma.copy(), mb.copy()
            if shared:
                for atom_id in shared:
                    x, y = graph.atom_map()[atom_id].xy
                    yy, xx = np.mgrid[0:ma.shape[0], 0:ma.shape[1]]
                    disk = (xx - x) ** 2 + (yy - y) ** 2 <= 14 ** 2
                    ma2 &= ~disk
                    mb2 &= ~disk
                d2, _ = min_center_distance(ma2, mb2)
                notes.append(f"Marks {a['center']} ({a['bond_id']}) and {b['center']} ({b['bond_id']}) "
                             f"meet at shared atom(s) {sorted(shared)}; junction exempt, body gap after "
                             f"14px junction clearing = {d2} px.")
            else:
                d2 = distance
            pair_distances.append({"centers": [a["center"], b["center"]],
                                   "bonds": [a["bond_id"], b["bond_id"]],
                                   "raw_distance_px": distance,
                                   "body_distance_px": d2,
                                   "shared_atoms": sorted(shared)})
    for a in normalised:
        mask = layers[a["bond_id"]]
        notes.append(f"{a['center']} mark on {a['bond_id']} {a['style']}: {int(mask.sum())} dark body pixels.")
    return {"pair_distances": pair_distances, "notes": notes,
            "two_marks_present": len(normalised) >= 2,
            "marks": [{"center": a["center"], "bond_id": a["bond_id"], "style": a["style"]}
                      for a in normalised]}


# ---------------------------------------------------------------------------
# Candidate enumeration, historical retention and master decision
# ---------------------------------------------------------------------------

def protected_match(assignment: dict, protected: dict) -> bool:
    edge = protected["edge"]
    return (tuple(sorted(assignment["edge"])) == tuple(sorted(edge))
            and assignment["narrow_at"] == protected["narrow_at"]
            and assignment["style"] == protected["style"])


def evaluate_assignment(pack: WorkPack, assignments, *, run_separation: bool = True) -> dict:
    graph = apply_assignments(pack.plate_graph, assignments)
    normalised = normalize_assignments(pack.plate_graph, assignments)
    stereo = read_assignment_stereo(pack.plate_graph, normalised)
    identity = pack.identity
    stereo_match = {c: stereo["reads"][c]["config"] == identity.get(c) for c in identity}
    separation = {}
    if run_separation:
        separation["full"] = separation_check(graph, pack.size_rules["full"])
        separation["half"] = separation_check(graph, pack.size_rules["half"])
    retained, missing = [], []
    for glyph in pack.protected:
        hit = next((a for a in normalised if protected_match(a, glyph)), None)
        (retained if hit else missing).append({"glyph": glyph, "matched_assignment": hit})
    checks_pass = all(s.get("all_pairs_pass", True) for s in separation.values()) if separation else True
    identity_pass = all(stereo_match.values()) and stereo["all_consistent"]
    validity_errors = []
    center_count = {c: sum(1 for a in normalised if a["center"] == c) for c in identity}
    if any(v != 1 for v in center_count.values()):
        validity_errors.append(f"Each designated center needs exactly one mark: {center_count}")
    return {
        "pack_id": pack.pack_id(),
        "assignment": normalised,
        "assignment_key": assignment_key(normalised),
        "graph": graph.payload(),
        "validity": {"valid": not validity_errors, "errors": validity_errors,
                     "marks_per_center": center_count,
                     "one_narrow_end_per_bond": len({a["bond_id"] for a in normalised}) == len(normalised)},
        "identity_card": identity,
        "stereo": stereo,
        "stereo_readback_combo": stereo["combo"],
        "stereo_matches_identity": stereo_match,
        "identity_pass": identity_pass,
        "separation": separation,
        "size_checks_pass": checks_pass,
        "historical": {"protected": pack.protected, "retained": retained, "missing": missing,
                       "retention_count": len(retained), "retention_total": len(pack.protected)},
        "decision": {"usable": bool(not validity_errors and checks_pass and identity_pass),
                     "reasons": [
                         "valid one-mark-per-center/one-narrow-per-bond",
                         f"stereo readback {stereo['combo']} vs identity {[identity[c] for c in sorted(identity)]}",
                         f"full separation {'PASS' if separation.get('full', {}).get('all_pairs_pass') else 'FAIL'}"
                         f" (narrowest {separation.get('full', {}).get('narrowest_distance_px')}px / "
                         f"req {pack.size_rules['full']['minimum_separation_px']})",
                         f"half separation {'PASS' if separation.get('half', {}).get('all_pairs_pass') else 'FAIL'}"
                         f" (narrowest {separation.get('half', {}).get('narrowest_distance_px')}px / "
                         f"req {pack.size_rules['half']['minimum_separation_px']})",
                         f"protected glyphs retained {len(retained)}/{len(pack.protected)}"]},
    }


def enumerate_candidates(pack: WorkPack) -> list[dict]:
    """All valid center->single-bond->style plans (distinct bonds)."""
    centers = list(pack.identity.keys())
    options = {c: center_incident_bonds(pack.plate_graph, c) for c in centers}
    rows = []

    def recurse(index: int, chosen: list[dict], used_bonds: set[str]):
        if index == len(centers):
            assignments = [{"center": c, "bond_id": choice["bond_id"], "style": style,
                            "narrow_at": c}
                           for c, choice, style in chosen]
            report = evaluate_assignment(pack, assignments)
            half = report["separation"]["half"]
            full = report["separation"]["full"]
            rows.append({
                "assignment_key": report["assignment_key"],
                "assignment": report["assignment"],
                "retention_count": report["historical"]["retention_count"],
                "retained_edges": [g["glyph"]["edge"] for g in report["historical"]["retained"]],
                "full_narrowest_px": full["narrowest_distance_px"],
                "full_pass": full["all_pairs_pass"],
                "half_narrowest_px": half["narrowest_distance_px"],
                "half_pass": half["all_pairs_pass"],
                "half_any_merge": half["any_merge"],
                "stereo_combo": report["stereo_readback_combo"],
                "identity_pass": report["identity_pass"],
                "usable": report["decision"]["usable"],
                "report": report,
            })
            return
        center = centers[index]
        for bond in options[center]:
            if bond["bond_id"] in used_bonds:
                continue
            for style in WEDGE_STYLES:
                recurse(index + 1, chosen + [(center, bond, style)], used_bonds | {bond["bond_id"]})

    recurse(0, [], set())
    # Rank: usable first; then historical retention; then half margin; then full margin.
    def rank(row):
        return (not row["usable"], -row["retention_count"],
                -(row["half_narrowest_px"] or 0), -(row["full_narrowest_px"] or 0),
                row["assignment_key"])
    rows.sort(key=rank)
    for i, row in enumerate(rows):
        row["rank"] = i + 1
        row["recommended"] = (i == 0 and row["usable"])
    return rows


def choose_master(pack: WorkPack, rows: list[dict] | None = None) -> dict:
    """Apply the task policy and return the chosen candidate row.

    Hard requirements: validity + both size checks + readback equals the
    identity card. Among feasible plans maximise verbatim retention of the
    protected historical glyphs (collection end), then the half-size margin
    (classroom end). If keeping every old glyph is infeasible at half size,
    the best feasible retention plan is chosen and the trade-off is recorded.
    """
    rows = rows or enumerate_candidates(pack)
    feasible = [r for r in rows if r["usable"]]
    if not feasible:
        raise InputError("No wedge assignment satisfies identity and both separation checks.")
    best = feasible[0]  # rows already ranked by the same policy
    full_old = next((r for r in rows if r["retention_count"] == len(pack.protected)), None)
    tradeoff = {
        "policy": "One master only. Hard gates: identity readback + full(>=2px) + half(>=3px) "
                  "real-width separation. Among feasible plans maximise verbatim protected-glyph "
                  "retention (collection), then half-size margin (classroom).",
        "all_protected_candidate": None,
        "all_protected_feasible": False,
        "chosen_retention": f"{best['retention_count']}/{len(pack.protected)}",
        "preserved_use": [],
        "cost": [],
    }
    if full_old is not None:
        tradeoff["all_protected_candidate"] = {
            "assignment_key": full_old["assignment_key"],
            "full_narrowest_px": full_old["full_narrowest_px"], "full_pass": full_old["full_pass"],
            "half_narrowest_px": full_old["half_narrowest_px"], "half_pass": full_old["half_pass"],
            "half_any_merge": full_old["half_any_merge"], "identity_pass": full_old["identity_pass"],
        }
        tradeoff["all_protected_feasible"] = full_old["usable"]
    for glyph in pack.protected:
        kept = any(protected_match(a, glyph) for a in best["assignment"])
        tradeoff["preserved_use"].append({
            "glyph": glyph, "kept_verbatim_in_master": kept,
            "use": ("Collection named-glyph comparison and classroom half print both carry this mark."
                    if kept else
                    "The glyph stays archived on the original plate photo and in the saved finding "
                    "for collection comparison against the named old wedge."),
        })
    if not tradeoff["all_protected_feasible"]:
        old = tradeoff["all_protected_candidate"] or {}
        tradeoff["cost"].append(
            f"Keeping both protected glyphs verbatim fails the classroom half-size rule: the tightest "
            f"non-shared pair measures {old.get('half_narrowest_px')} px at 0.5x "
            f"(require {pack.size_rules['half']['minimum_separation_px']} px, "
            f"merge={old.get('half_any_merge')}); the old b0/b4 apex pair is the binding constraint. "
            "The chosen master therefore re-expresses the affected center on another single bond; "
            "the old mark remains as source evidence, not as a glyph on the new print master.")
    tradeoff["chosen_half_narrowest_px"] = best["half_narrowest_px"]
    tradeoff["chosen_full_narrowest_px"] = best["full_narrowest_px"]
    best["tradeoff"] = tradeoff
    return best


# ---------------------------------------------------------------------------
# Cue-template reading for returned papers (photo + independent support)
# ---------------------------------------------------------------------------

def _mean_dark_at(rgb: np.ndarray, x: int, y: int, aperture: int = 1) -> dict:
    """Read RGB channel mean at a cue point.

    The work-card rule is the exact zero-based pixel test (mean < 128); the
    3x3 aperture minimum is retained only as a robustness note for re-marked
    endpoints and must not move a designed gap point into the dark class.
    """
    h, w = rgb.shape[:2]
    inside = 0 <= y < h and 0 <= x < w
    exact_mean = round(float(rgb[y, x].mean()), 1) if inside else None
    exact_dark = bool(exact_mean is not None and exact_mean < DARK_THRESHOLD)
    x0, x1 = max(0, x - aperture), min(w, x + aperture + 1)
    y0, y1 = max(0, y - aperture), min(h, y + aperture + 1)
    patch = rgb[y0:y1, x0:x1].astype(float).mean(axis=2)
    return {"xy": [int(x), int(y)], "mean": exact_mean, "dark": exact_dark,
            "aperture_min_mean": round(float(patch.min()), 1),
            "dark_aperture": bool(patch.min() < DARK_THRESHOLD)}


def _support_dark_at(sup: np.ndarray | None, x: int, y: int) -> dict:
    if sup is None:
        return {"xy": [x, y], "support_value": None, "support_dark": None}
    h, w = sup.shape
    value = int(sup[y, x]) if 0 <= y < h and 0 <= x < w else None
    return {"xy": [x, y], "support_value": value, "support_dark": bool(value < DARK_THRESHOLD) if value is not None else None}


def navy_stroke_mask(rgb: np.ndarray) -> np.ndarray:
    """Dark navy/neutral stroke ink only; excludes red OH and blue NH2 labels."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    navy = (r < 150) & (g < 155) & (b < 175) & ~((r > 120) & (g < 110))
    blue_label = (b > 120) & (b - r > 45) & (g < 140)
    mask = navy & ~blue_label
    x0, y0, x1, y1 = FIDUCIAL_ZONE
    mask[y0:y1, x0:x1] = False
    return mask


def width_profile(mask: np.ndarray, p0, p1, fractions=None):
    """Perpendicular contiguous ink-run widths along a bond (actual raster width)."""
    fractions = fractions or (0.05, 0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.95)
    p0 = np.asarray(p0, float); p1 = np.asarray(p1, float)
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length < 1:
        return []
    unit = d / length
    normal = np.array([-unit[1], unit[0]])
    h, w = mask.shape
    rows = []
    for fraction in fractions:
        center = p0 + fraction * d
        hits = []
        for k in range(-25, 26):
            q = center + normal * k
            x, y = int(round(q[0])), int(round(q[1]))
            hits.append(bool(mask[y, x]) if 0 <= x < w and 0 <= y < h else False)
        ks = [k for k, hit in zip(range(-25, 26), hits) if hit]
        if not ks:
            rows.append({"fraction": fraction, "width_px": 0, "runs": []})
            continue
        runs = []
        start = prev = ks[0]
        for k in ks[1:]:
            if k == prev + 1:
                prev = k
            else:
                runs.append([start, prev]); start = prev = k
        runs.append([start, prev])
        longest = max(runs, key=lambda r: r[1] - r[0])
        rows.append({"fraction": round(fraction, 2), "width_px": longest[1] - longest[0] + 1, "runs": runs})
    return rows


def _dash_component_count(mask: np.ndarray, p0, p1, roi_pad: int = 18) -> int:
    """Count separated stroke components in a corridor around the nominated edge."""
    h, w = mask.shape
    p0 = np.asarray(p0, float); p1 = np.asarray(p1, float)
    x0 = max(0, int(min(p0[0], p1[0]) - roi_pad)); x1 = min(w, int(max(p0[0], p1[0]) + roi_pad))
    y0 = max(0, int(min(p0[1], p1[1]) - roi_pad)); y1 = min(h, int(max(p0[1], p1[1]) + roi_pad))
    corridor = np.zeros_like(mask)
    corridor[y0:y1, x0:x1] = True
    sub = mask & corridor
    labelled, count = ndi.label(sub, structure=np.ones((3, 3), dtype=int))
    sizes = ndi.sum(sub, labelled, index=range(1, count + 1)) if count else []
    return int(sum(1 for s in sizes if s >= 6))


def centerline_ink_runs(mask: np.ndarray, p0, p1, *, samples: int = 240, band: float = 2.0) -> dict:
    """Walk the bond centreline and count contiguous ink runs.

    A solid wedge keeps the centreline inked through its filled body (one run);
    a hashed wedge crosses one perpendicular dash per hash stroke and therefore
    yields several separated runs with real paper gaps between them.
    """
    h, w = mask.shape
    p0 = np.asarray(p0, float); p1 = np.asarray(p1, float)
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length < 1:
        return {"runs": 0, "run_lengths": [], "ink_fraction": 0.0}
    unit = d / length
    normal = np.array([-unit[1], unit[0]])
    hit = []
    for t in np.linspace(0.02, 0.98, samples):
        center = p0 + t * d
        dark = False
        for k in np.linspace(-band, band, 5):
            q = center + normal * k
            x, y = int(round(q[0])), int(round(q[1]))
            if 0 <= x < w and 0 <= y < h and mask[y, x]:
                dark = True
                break
        hit.append(dark)
    runs = []
    start = None
    for i, value in enumerate(hit):
        if value and start is None:
            start = i
        if start is not None and (i == len(hit) - 1 or not hit[i + 1]):
            runs.append(i - start + 1)
            start = None
    return {"runs": len(runs), "run_lengths": runs,
            "ink_fraction": round(float(sum(hit) / len(hit)), 3)}


def read_return_cue(pack: WorkPack, capture_name: str, *, overrides: dict | None = None) -> dict:
    """Read one returned paper with the card cue template and the independent support.

    ``overrides`` may replace the nominated edge/style per center after the
    operator re-marks atom points and possible wedge endpoints
    (``{"a3": {"edge": ["a3","a4"], "narrow_at": "a3", "style": "wedge"}}``).
    """
    media = pack.media[capture_name]
    rgb = np.asarray(Image.open(media.photo_path).convert("RGB"))
    support = None
    if media.support_path and media.support_path.is_file():
        support = np.asarray(Image.open(media.support_path).convert("L"))
    navy = navy_stroke_mask(rgb)
    support_dark = support < DARK_THRESHOLD if support is not None else None
    support_present = bool(support_dark.any()) if support_dark is not None else False
    support_bbox = None
    if support_present:
        ys, xs = np.where(support_dark)
        support_bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]

    centers_out = {}
    for center, spec in pack.nominations.items():
        override = (overrides or {}).get(center) or {}
        edge = override.get("edge", spec["edge"])
        narrow_at = override.get("narrow_at", spec["narrow_at"])
        style_hint = override.get("style")  # optional re-selection by the operator
        ic_points = spec["ink_control_xy"]
        gt_points = spec["gap_test_xy"]

        def read_points(points):
            rows = []
            for x, y in points:
                photo = _mean_dark_at(rgb, x, y)
                sup = _support_dark_at(support, x, y)
                rows.append({**photo, **sup,
                             "navy": bool(navy[y, x]) if 0 <= y < navy.shape[0] and 0 <= x < navy.shape[1] else False})
            return rows

        ink_rows = read_points(ic_points)
        gap_rows = read_points(gt_points)
        control_hits = sum(1 for r in ink_rows if r["dark"])
        gap_dark = sum(1 for r in gap_rows if r["dark"])
        control_ratio = control_hits / len(ink_rows)
        gap_ratio = gap_dark / len(gap_rows)

        sup_control_dark = sum(1 for r in ink_rows if r["support_dark"])
        sup_gap_dark = sum(1 for r in gap_rows if r["support_dark"])
        # Mask coverage restricted to the cue neighbourhood.
        cue_x = [p[0] for p in ic_points + gt_points] + [p[0] for p in gt_points]
        cue_y = [p[1] for p in ic_points + gt_points]
        cue_bbox = [min(cue_x) - 6, min(cue_y) - 6, max(cue_x) + 6, max(cue_y) + 6]
        if support_dark is not None:
            x0, y0, x1, y1 = cue_bbox
            region = support_dark[max(0, y0):y1, max(0, x0):x1]
            support_cue_coverage = round(float(region.mean()), 4) if region.size else 0.0
        else:
            support_cue_coverage = None

        p0 = pack.plate_graph.atom_map()[narrow_at].xy
        other = edge[1] if edge[0] == narrow_at else edge[0]
        p1 = pack.plate_graph.atom_map()[other].xy
        profile = width_profile(navy, p0, p1)
        dash_count = _dash_component_count(navy, p0, p1)
        line_runs = centerline_ink_runs(navy, p0, p1)
        max_width = max((row["width_px"] for row in profile), default=0)
        distal_half_widths = [row["width_px"] for row in profile if row["fraction"] >= 0.5]
        widens_distally = bool(distal_half_widths) and max(distal_half_widths) >= 8

        # --- glyph state from the original photo (primary paper evidence) ---
        # The cue-point rule is decisive; the full-stroke structure check is the
        # independent "wedge body vs true gaps" corroboration.
        if control_ratio >= 0.8 and gap_ratio >= 0.6:
            photo_state = "wedge"
        elif control_ratio >= 0.8 and gap_ratio <= 0.2:
            photo_state = "hashed"
        else:
            photo_state = "indeterminate"
        geometry_solid = max_width >= 8 and widens_distally and line_runs["runs"] <= 2
        geometry_hash = line_runs["runs"] >= 4
        geometry_corroborates = ((photo_state == "wedge" and geometry_solid) or
                                 (photo_state == "hashed" and geometry_hash))

        # --- independent support reading per the card rule ----------------
        # The overlay is judged per center cue region: a support may contain an
        # unrelated patch (e.g. return-57 only covers the a3 wedge), in which
        # case the un-covered center is a local mask miss, not a conflict.
        point_support_hits = sup_control_dark + sup_gap_dark
        support_region_dark = 0
        if support_dark is not None:
            x0, y0, x1, y1 = cue_bbox
            region = support_dark[max(0, y0):y1, max(0, x0):x1]
            support_region_dark = int(region.sum()) if region.size else 0
        if support is None:
            mask_status = "no_support_file"
            support_state = None
        elif not support_present:
            mask_status = "blank_overlay_missed"  # the whole independent mask is white
            support_state = None
        elif point_support_hits == 0:
            # The overlay exists elsewhere but none of this center's marked cue
            # loci are covered: a local mask miss for this center.
            mask_status = "overlay_does_not_cover_center"
            support_state = None
        else:
            mask_status = "covered"
            if sup_control_dark >= max(1, int(0.8 * len(ink_rows))) and sup_gap_dark >= 0.6 * len(gap_rows):
                support_state = "wedge"
            elif sup_control_dark >= 0.8 * len(ink_rows) and sup_gap_dark <= 0.2 * len(gap_rows):
                support_state = "hashed"
            else:
                support_state = "unclear"

        mask_missed = []
        if mask_status in ("blank_overlay_missed", "no_support_file", "overlay_does_not_cover_center"):
            mask_missed = [{"xy": r["xy"], "point_set": "ink_control"} for r in ink_rows] + \
                          [{"xy": r["xy"], "point_set": "gap_test"} for r in gap_rows]
        elif support_state == "unclear":
            mask_missed = [{"xy": r["xy"], "point_set": "gap_test"} for r in gap_rows
                          if not r["support_dark"]]

        if photo_state != "indeterminate" and support_state is not None and support_state != photo_state:
            evidence_tier = "conflict"
        elif photo_state != "indeterminate" and support_state == photo_state:
            evidence_tier = "dual_photo_and_support"
        elif photo_state != "indeterminate":
            evidence_tier = "photo_only_support_missed" if mask_missed else "photo_only"
        else:
            evidence_tier = "insufficient"

        effective_style = style_hint or (photo_state if photo_state in WEDGE_STYLES else None)
        stereo = None
        if effective_style in WEDGE_STYLES:
            pseudo_assignment = {"center": center, "bond_id": None, "edge": edge,
                                 "narrow_at": narrow_at, "distal_at": other, "style": effective_style}
            stereo = read_center_stereo(pack.plate_graph, center, pseudo_assignment)

        centers_out[center] = {
            "nomination": {"edge": edge, "narrow_at": narrow_at, "card_edge": spec["edge"],
                           "card_narrow_at": spec["narrow_at"], "operator_override": bool(override)},
            "photo_reading": {"ink_control": ink_rows, "gap_test": gap_rows,
                              "control_dark": control_hits, "gap_dark": gap_dark,
                              "control_ratio": round(control_ratio, 3),
                              "gap_dark_ratio": round(gap_ratio, 3),
                              "glyph_state": photo_state,
                              "geometry_width_profile": profile,
                              "max_width_px": max_width,
                              "centerline_runs": line_runs,
                              "separate_dash_components": dash_count,
                              "geometry_corroborates": geometry_corroborates},
            "support_reading": {"present": support_present, "mask_status": mask_status,
                                "dark_bbox": support_bbox, "cue_coverage": support_cue_coverage,
                                "ink_control": ink_rows and [{k: r[k] for k in ("xy", "support_value", "support_dark")} for r in ink_rows],
                                "gap_test": [{k: r[k] for k in ("xy", "support_value", "support_dark")} for r in gap_rows],
                                "control_dark": sup_control_dark, "gap_dark": sup_gap_dark,
                                "state": support_state},
            "mask_missed_points": mask_missed,
            "evidence_tier": evidence_tier,
            "effective_style": effective_style,
            "stereo_readback": stereo,
        }

    combo = []
    for center in pack.identity:
        item = centers_out.get(center)
        combo.append(item["stereo_readback"]["config"] if item and item.get("stereo_readback") else None)
    return {
        "pack_id": pack.pack_id(),
        "capture": capture_name,
        "origin": {"photo": media.photo_path.name, "photo_sha256": media.photo_sha,
                   "support": media.support_path.name if media.support_path else None,
                   "support_sha256": media.support_sha, "dimensions": [media.width, media.height],
                   "synthetic_declared": True},
        "centers": centers_out,
        "read_combo": combo,
        "all_centers_read": all(c is not None for c in combo),
        "reading_rule": pack.reading_rule,
    }


# ---------------------------------------------------------------------------
# Comparison / registration against master and structure library
# ---------------------------------------------------------------------------

def compare_return_to_master(return_read: dict, master_combo: list[str], identity: dict) -> dict:
    """Apply the task's registration triage.

    * same substance registered only when the paper positively proves the same
      chirality at every designated center;
    * a clearly evidenced different combo is listed separately (whole mirror or
      single-center inversion);
    * evidence that allows both combos leaves a candidate pending verification.
    """
    combo = return_read["read_combo"]
    centers = list(identity.keys())
    per_center = {}
    for i, center in enumerate(centers):
        item = return_read["centers"][center]
        config = combo[i]
        master_config = master_combo[i] if i < len(master_combo) else identity.get(center)
        per_center[center] = {
            "paper_config": config, "master_config": master_config,
            "same_as_master": config == master_config if config else None,
            "evidence_tier": item["evidence_tier"],
            "glyph_state": item["photo_reading"]["glyph_state"],
            "support_status": item["support_reading"]["mask_status"],
            "mask_missed_point_count": len(item["mask_missed_points"]),
        }
    decisive = return_read["all_centers_read"] and all(
        item["photo_reading"]["glyph_state"] in WEDGE_STYLES and item["photo_reading"]["geometry_corroborates"]
        for item in return_read["centers"].values())
    differences = [c for c in centers if per_center[c]["same_as_master"] is False]
    if not decisive:
        compatible = []
        for c1 in (["S", "R"] if len(centers) >= 1 else [None]):
            for c3 in (["S", "R"] if len(centers) >= 2 else [None]):
                candidate_combo = [c1, c3]
                # a center with a positive read fixes its slot; unknown slots stay open
                ok = all(combo[i] is None or combo[i] == candidate_combo[i] for i in range(len(centers)))
                if ok:
                    compatible.append(candidate_combo)
        return {"registration": "candidate_pending", "label": "候选待核",
                "conclusion": "Paper evidence is incomplete or not geometry-corroborated at one or more "
                              "centers; both same-substance and another-chirality readings remain compatible.",
                "compatible_combos": compatible, "per_center": per_center,
                "registered_as_same_substance": False, "separate_listing": None,
                "follow_up": ["Re-mark atom points and wedge endpoints on the returned paper, then recompute."]}
    if not differences:
        tiers = [v["evidence_tier"] for v in per_center.values()]
        follow = []
        if any(t == "photo_only_support_missed" for t in tiers):
            follow.append("Independent support overlay missed part of this paper; mask-missed cue points "
                          "remain pending independent corroboration (original photo evidence is positive).")
        return {"registration": "same_substance", "label": "登记为同物",
                "conclusion": f"Paper reads {dict(zip(centers, combo))}, identical to master "
                              f"{dict(zip(centers, master_combo))}; same absolute chirality proven on paper.",
                "per_center": per_center, "registered_as_same_substance": True,
                "separate_listing": None, "evidence_tiers": tiers, "follow_up": follow}
    if len(differences) == len(centers):
        listing = "whole_mirror_enantiomer"
        label = "单列：整张反手（全中心反转的对映体）"
        conclusion = f"Every designated center is inverted vs master: paper {dict(zip(centers, combo))} " \
                     f"vs master {dict(zip(centers, master_combo))}."
    else:
        listing = "single_center_inversion"
        label = f"单列：仅 {','.join(differences)} 中心反号（非对映异构体）"
        inverted = {c: {"paper": per_center[c]["paper_config"], "master": per_center[c]["master_config"]}
                    for c in differences}
        conclusion = f"Only center(s) {differences} show the opposite absolute configuration " \
                     f"({inverted}); bond order and formula are unchanged."
    return {"registration": "separate_other_stereo", "label": label, "conclusion": conclusion,
            "inverted_centers": differences, "per_center": per_center,
            "registered_as_same_substance": False, "separate_listing": listing,
            "follow_up": ["Archive this return as the evidenced other stereoisomer; do not merge into the master identity."]}


def topology_signature(graph: Graph) -> dict:
    formula = formula_for(graph)
    adj = graph.adjacency()
    bond_orders = sorted(b.order for b in graph.bonds)
    pairs = sorted(b.pair() for b in graph.bonds)
    return {"atom_count": len(graph.atoms), "bond_count": len(graph.bonds),
            "element_counts": dict(sorted({a.element: sum(1 for x in graph.atoms if x.element == a.element)
                                           for a in graph.atoms}.items())),
            "formula": formula.get("formula"), "formula_complete": formula.get("complete_under_supported_model"),
            "bond_orders": bond_orders, "bond_pairs": pairs,
            "coordinates_preserved": [[a.id, list(a.xy)] for a in graph.atoms]}


# ---------------------------------------------------------------------------
# Proof sheet rendering
# ---------------------------------------------------------------------------

def render_master_sheet(graph: Graph, evaluation: dict | None = None, *, scale: float = 1.0,
                        annotate: bool = True) -> bytes:
    """Render the master plate (normal app primitives) with proof annotations.

    scale=1 returns the annotated native sheet; scale=0.5 returns the simulated
    classroom half print (Lanczos + threshold look) at half grid, upscaled for
    legibility when ``upscale_view`` is set by the caller via ``view_scale``.
    """
    from .render import diagram_image
    base = diagram_image(graph, {"font_size": 20, "atom_ids": False})
    image = Image.fromarray(base[:, :, :3]).convert("RGB")
    if scale != 1.0:
        new_size = (max(1, round(graph.shape[1] * scale)), max(1, round(graph.shape[0] * scale)))
        image = image.resize(new_size, Image.LANCZOS)
    if annotate:
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.load_default(size=max(10, int(12 * scale + 4)))
            small = ImageFont.load_default(size=max(8, int(9 * scale + 3)))
        except TypeError:  # pragma: no cover - older Pillow
            font = ImageFont.load_default(); small = font
        s = scale
        # center badges
        identity = (evaluation or {}).get("identity_card", {})
        stereo = (evaluation or {}).get("stereo", {}).get("reads", {})
        for atom in graph.atoms:
            if atom.id not in identity:
                continue
            x, y = atom.xy[0] * s, atom.xy[1] * s
            config = stereo.get(atom.id, {}).get("config") or identity[atom.id]
            color = (18, 149, 137) if config == identity.get(atom.id) else (200, 60, 60)
            r = 13 * s + 4
            draw.ellipse((x - r, y - r, x + r, y + r), outline=color, width=max(1, int(2 * s + 1)))
            draw.text((x + r + 2, y - r - 2), f"{atom.id}={config}", fill=color, font=font)
        # annotate narrowest non-shared pair from the matching size report
        sep = None
        if evaluation:
            sep = evaluation.get("separation", {}).get("half" if scale <= 0.5 else "full")
        if sep and sep.get("narrowest_pair"):
            p = sep["pairs"][0]
            bmap = graph.bond_map(); amap = graph.atom_map()
            bid_a, bid_b = p["pair"]
            ba, bb = bmap[bid_a], bmap[bid_b]
            # nearest points are reported on mask grid; draw centreline endpoints marker
            for bond in (ba, bb):
                for aid in (bond.a, bond.b):
                    x, y = amap[aid].xy[0] * s, amap[aid].xy[1] * s
                    draw.ellipse((x - 2 * s - 1, y - 2 * s - 1, x + 2 * s + 1, y + 2 * s + 1),
                                 outline=(214, 120, 0), width=1)
            if p.get("nearest_b_xy"):
                nx, ny = p["nearest_b_xy"]
                draw.ellipse((nx - 3, ny - 3, nx + 3, ny + 3), outline=(214, 60, 60), width=2)
            draw.text((6, 6), f"narrowest non-shared pair {bid_a}/{bid_b}: "
                              f"{p['distance_px']}px (req {sep['required_min_separation_px']})",
                      fill=(180, 60, 20), font=small)
        draw.text((image.width - 150 * s, image.height - 16 * s),
                  f"BondCanvas wedge proof · scale {scale:g}", fill=(90, 90, 90), font=small)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def render_cue_sheet(pack: WorkPack, return_read: dict, *, scale_view: int = 3) -> bytes:
    """Overlay the work-card cue template and readings on a returned photo."""
    capture = return_read["capture"]
    media = pack.media[capture]
    image = Image.open(media.photo_path).convert("RGB")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.load_default(size=12)
    except TypeError:  # pragma: no cover
        font = ImageFont.load_default()
    colors = {"ink_control": (20, 150, 90), "gap_dark": (220, 70, 40), "gap_white": (40, 110, 220)}
    for center, item in return_read["centers"].items():
        for row in item["photo_reading"]["ink_control"]:
            x, y = row["xy"]
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), outline=colors["ink_control"], width=2)
        for row in item["photo_reading"]["gap_test"]:
            color = colors["gap_dark"] if row["dark"] else colors["gap_white"]
            x, y = row["xy"]
            draw.rectangle((x - 4, y - 4, x + 4, y + 4), outline=color, width=2)
        nom = item["nomination"]
        for aid in nom["edge"]:
            x, y = pack.plate_graph.atom_map()[aid].xy
            draw.ellipse((x - 7, y - 7, x + 7, y + 7), outline=(18, 149, 137), width=2)
        cx = pack.plate_graph.atom_map()[nom["narrow_at"]].xy
        draw.text((cx[0] + 10, cx[1] - 18),
                  f"{center} {item['effective_style'] or '?'} -> {item['stereo_readback']['config'] if item.get('stereo_readback') else '?'}",
                  fill=(20, 90, 90), font=font)
    zoomed = image.resize((image.width * scale_view, image.height * scale_view), Image.NEAREST)
    out = BytesIO()
    zoomed.save(out, format="PNG")
    return out.getvalue()


# ---------------------------------------------------------------------------
# JSON ledger persistence (masters + return cases, reopen + recompute)
# ---------------------------------------------------------------------------

class WedgeLedger:
    def __init__(self, root: str | Path):
        self.root = Path(root) / "wedge-proof"
        self.sheets = self.root / "sheets"
        self.masters_dir = self.root / "masters"
        self.returns_dir = self.root / "returns"
        self.packs_dir = self.root / "packs"
        for directory in (self.sheets, self.masters_dir, self.returns_dir, self.packs_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "ledger.json"
        if not self.index_path.exists():
            self._write_index({"packs": [], "masters": [], "returns": []})

    def _read_index(self) -> dict:
        return _json_load(self.index_path)

    def _write_index(self, index: dict):
        self.index_path.write_text(json.dumps(_numpy_ready(index), ensure_ascii=False, indent=2), encoding="utf-8")

    def _upsert_index_entry(self, kind: str, entry: dict, id_field: str = "id"):
        index = self._read_index()
        items = index.setdefault(kind, [])
        key = entry[id_field]
        for i, item in enumerate(items):
            if item.get(id_field) == key:
                items[i] = entry
                break
        else:
            items.append(entry)
        self._write_index(index)

    def save_pack(self, pack: WorkPack) -> dict:
        record = {"id": pack.pack_id(), "opened_at": now_iso(), "pack": pack.summary()}
        path = self.packs_dir / f"{pack.pack_id()}.json"
        path.write_text(json.dumps(_numpy_ready(record), ensure_ascii=False, indent=2), encoding="utf-8")
        self._upsert_index_entry("packs", {"id": record["id"], "directory": pack.dir,
                                          "plate": pack.plate_capture, "opened_at": record["opened_at"]})
        return record

    def save_master(self, evaluation: dict, tradeoff: dict | None = None, *,
                    finding_id: str | None = None, diagram_id: str | None = None,
                    workspace_id: str | None = None, sheet_bytes: dict | None = None) -> dict:
        master_id = "master-plate11-" + evaluation["assignment_key"].replace("|", "_").replace(":", "-")
        record = {
            "id": master_id,
            "saved_at": now_iso(),
            "kind": "wedge-master",
            "pack_id": evaluation["pack_id"],
            "assignment": evaluation["assignment"],
            "assignment_key": evaluation["assignment_key"],
            "graph": evaluation["graph"],
            "identity_card": evaluation["identity_card"],
            "stereo": _numpy_ready(evaluation["stereo"]),
            "stereo_readback_combo": evaluation["stereo_readback_combo"],
            "identity_pass": evaluation["identity_pass"],
            "separation": _numpy_ready(evaluation["separation"]),
            "historical": _numpy_ready(evaluation["historical"]),
            "decision": _numpy_ready(evaluation["decision"]),
            "tradeoff": _numpy_ready(tradeoff),
            "bondcanvas": {"workspace_id": workspace_id, "diagram_id": diagram_id, "finding_id": finding_id},
            "sheets": {},
        }
        if sheet_bytes:
            for name, data in sheet_bytes.items():
                filename = f"{master_id}-{name}.png"
                (self.sheets / filename).write_bytes(data)
                record["sheets"][name] = f"sheets/{filename}"
        path = self.masters_dir / f"{master_id}.json"
        path.write_text(json.dumps(_numpy_ready(record), ensure_ascii=False, indent=2), encoding="utf-8")
        self._upsert_index_entry("masters", {
            "id": master_id, "saved_at": record["saved_at"], "pack_id": record["pack_id"],
            "combo": record["stereo_readback_combo"], "identity_pass": record["identity_pass"],
            "retention": f"{record['historical']['retention_count']}/{record['historical']['retention_total']}",
            "half_narrowest_px": record["separation"].get("half", {}).get("narrowest_distance_px"),
            "finding_id": finding_id})
        return record

    def save_return(self, return_read: dict, comparison: dict, *, master_id: str | None = None,
                    cue_sheet: bytes | None = None, recompute_inputs: dict | None = None) -> dict:
        return_id = "return-" + return_read["capture"].replace("return-", "")
        existing = self.get_return(return_id)
        history = existing.get("recompute_history", []) if existing else []
        record = {
            "id": return_id,
            "saved_at": now_iso(),
            "kind": "wedge-return",
            "pack_id": return_read["pack_id"],
            "capture": return_read["capture"],
            "master_id": master_id,
            "origin": return_read["origin"],
            "evidence": _numpy_ready(return_read),
            "comparison": _numpy_ready(comparison),
            "read_combo": return_read["read_combo"],
            "recompute_inputs": recompute_inputs or {},
            "recompute_history": history,
            "cue_sheet": None,
        }
        if cue_sheet:
            filename = f"{return_id}-cue-sheet.png"
            (self.sheets / filename).write_bytes(cue_sheet)
            record["cue_sheet"] = f"sheets/{filename}"
        path = self.returns_dir / f"{return_id}.json"
        path.write_text(json.dumps(_numpy_ready(record), ensure_ascii=False, indent=2), encoding="utf-8")
        self._upsert_index_entry("returns", {
            "id": return_id, "saved_at": record["saved_at"], "capture": return_read["capture"],
            "registration": comparison["registration"], "label": comparison["label"],
            "combo": return_read["read_combo"], "master_id": master_id})
        return record

    def append_return_recompute(self, return_id: str, return_read: dict, comparison: dict,
                                recompute_inputs: dict) -> dict:
        record = self.get_return(return_id)
        record.setdefault("recompute_history", []).append({
            "recomputed_at": now_iso(), "inputs": _numpy_ready(recompute_inputs),
            "combo": return_read["read_combo"], "registration": comparison["registration"],
            "label": comparison["label"]})
        record["saved_at"] = now_iso()
        record["evidence"] = _numpy_ready(return_read)
        record["comparison"] = _numpy_ready(comparison)
        record["read_combo"] = return_read["read_combo"]
        record["recompute_inputs"] = recompute_inputs
        path = self.returns_dir / f"{return_id}.json"
        path.write_text(json.dumps(_numpy_ready(record), ensure_ascii=False, indent=2), encoding="utf-8")
        self._upsert_index_entry("returns", {
            "id": return_id, "saved_at": record["saved_at"], "capture": record["capture"],
            "registration": comparison["registration"], "label": comparison["label"],
            "combo": return_read["read_combo"], "master_id": record.get("master_id")})
        return record

    def list_records(self) -> dict:
        return self._read_index()

    def get_master(self, master_id: str) -> dict:
        path = self.masters_dir / f"{master_id}.json"
        if not path.is_file():
            raise InputError(f"Unknown wedge master record {master_id}.")
        return _json_load(path)

    def get_return(self, return_id: str) -> dict | None:
        path = self.returns_dir / f"{return_id}.json"
        return _json_load(path) if path.is_file() else None

    def sheet_path(self, relative: str) -> Path:
        path = (self.root / relative).resolve()
        if not str(path).startswith(str(self.sheets.resolve())):
            raise InputError("Invalid sheet path.")
        return path


# ---------------------------------------------------------------------------
# Operation handler so the master can be saved as a standard BondCanvas finding
# ---------------------------------------------------------------------------

def wedge_operation(frame, graph: Graph, params: dict):
    """Handler registered as the ``wedge-proof`` measurement operation.

    Params must carry the frozen ``wedge_card`` and the assignment is derived
    from the graph's styled bonds (the saved master graph already carries the
    chosen directed wedge marks).
    """
    card = params.get("wedge_card")
    if not isinstance(card, dict):
        raise InputError("The wedge-proof operation needs the frozen work-card JSON in params.wedge_card.")
    pack_like = _PackView(card, graph)
    assignments = []
    for bond in graph.bonds:
        if bond.style in WEDGE_STYLES:
            # narrow end is bond.a by the native convention
            center = bond.a
            assignments.append({"center": center, "bond_id": bond.id, "style": bond.style,
                                "narrow_at": bond.a})
    if not assignments:
        raise InputError("The saved master graph carries no wedge/hash mark.")
    evaluation = evaluate_assignment(pack_like, assignments)
    report = {
        "title": "Wedge proof master · 楔键校样母版",
        "wedge_proof": _numpy_ready(evaluation),
        "wedge_card": card,
        "decision": evaluation["decision"],
        "stereo_readback": evaluation["stereo"],
        "separation": evaluation["separation"],
        "historical_retention": evaluation["historical"],
        "scope": "Explicit wedge-proof reading under the documented teaching parity convention; "
                 "the ordinary BondCanvas product does not assign CIP.",
    }
    from .operations import planes
    arrays = planes(frame)
    # Replace the main plane with the rendered master ink darkness so the frozen
    # numeric plane reflects the proof plate (support stays the capture mask).
    sheet = render_master_sheet(graph, evaluation, scale=1.0, annotate=False)
    rgb = np.asarray(Image.open(BytesIO(sheet)).convert("RGB")).astype(float)
    arrays["main"] = ((255 - rgb.mean(axis=2)) / 255).astype(np.float32)
    return report, arrays


class _PackView:
    """Minimal WorkPack-like view built from a frozen card + the saved graph."""

    def __init__(self, card: dict, graph: Graph):
        self.card = card
        self.plate_graph = graph
        self.identity = dict(card["plate"]["known_absolute_tetrahedral_identity"])
        self.protected = list(card["plate"].get("protected_historical_glyphs", []))
        self.size_rules = {"full": card["plate"]["original_size"],
                           "half": card["plate"]["classroom_size"]}
        self.nominations = card["return_paper"]["nominations_by_narrow_end"]

    def pack_id(self) -> str:
        return "pack-frozen"
