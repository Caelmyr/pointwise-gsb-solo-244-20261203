"""Correct CIP + stroke separation / half-scale survival lab."""
import json, os
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
import sys
sys.path.insert(0, '/workspace')
from bondcanvas.geometry import label_boxes, clip_ends
from bondcanvas.model import Graph

D = '/workspace/data/stereo-paper-inputs'
card = json.load(open(os.path.join(D, 'work-card.json')))
plate_raw = json.load(open(os.path.join(D, 'plate-11-graph.bcg')))
H, W = 292, 448
from hashlib import sha256
photo_bytes = open(os.path.join(D, 'plate-11.png'), 'rb').read()
plate_raw.setdefault('schema', 'bondcanvas-graph-1')
plate_raw['shape'] = [H, W]
plate_raw['original_sha256'] = sha256(photo_bytes).hexdigest()
plate_raw['synthetic'] = True
graph = Graph.read(plate_raw)
atoms = graph.atom_map()
adj = graph.adjacency()

Z = {'H':1,'C':6,'N':7,'O':8,'F':9}

def implicit_h_count(a):
    obs = sum(b.order for b in adj[a.id].values())
    if a.element == 'C': return max(0, 4-obs)
    if a.element == 'O': return max(0, 2-obs)
    if a.element == 'N': return max(0, 3-obs)
    return 0

def cip_ranks(center_id):
    """Proper CIP: sphere1 neighbor Z; tie -> sphere2 attached-atom Z lists (excl center)."""
    c = atoms[center_id]
    nbrs = list(adj[center_id].keys())
    def sphere1(nid):
        return Z[atoms[nid].element]
    def sphere2(nid):
        vals = []
        for m, b in adj[nid].items():
            if m == center_id: continue
            vals.append(Z[atoms[m].element])
        vals += [1]*implicit_h_count(atoms[nid])
        return tuple(sorted(vals, reverse=True))
    # sort by (sphere1 desc, sphere2 desc tuple)
    ranked = sorted(nbrs, key=lambda n: (sphere1(n), sphere2(n)), reverse=True)
    ranks = {nid: i+1 for i, nid in enumerate(ranked)}
    return ranks, len(ranked)+1  # H gets lowest rank

for c in ['a1','a3']:
    ranks, hr = cip_ranks(c)
    print(c, 'ranks', ranks, 'H rank', hr, 'implicit H', implicit_h_count(atoms[c]))

# ---------- rasterize each bond onto its own layer with app primitives ----------
INK = (38, 44, 53)

def bond_layer(graph, bond, scale=1.0, wedge_half=6.0, hash_half_max=5.0, line_width=2,
               font_size=20, threshold=128, resample_lanczos=True):
    """Render one bond stroke at native coords, then (if scale!=1) downscale like the print."""
    boxes = {row['atom_id']: row for row in label_boxes(graph, {'font_size': font_size})}
    a = atoms[bond.a].xy; b = atoms[bond.b].xy
    first, last = clip_ends(a, b, boxes.get(bond.a), boxes.get(bond.b))
    # scale coordinates for target? We render native then resize whole layer.
    img = Image.new('L', (W, H), 0)  # 0 = no ink (black ink? use white bg)
    # Use mode L where ink=255 for easy mask; draw ink as 255
    draw = ImageDraw.Draw(img)
    f = np.asarray(first, float); l = np.asarray(last, float)
    d = l - f; length = float(np.linalg.norm(d))
    if length < 1:
        return np.zeros((H, W), bool)
    n = np.array([-d[1], d[0]])/length
    style = bond.style
    if style == 'wedge':
        pts = [tuple(f), tuple(l + n*wedge_half), tuple(l - n*wedge_half)]
        draw.polygon(pts, fill=255)
    elif style == 'hashed':
        for frac in np.linspace(.1, .95, 8):
            ctr = f + frac*d
            half = .5 + frac*hash_half_max
            p1 = tuple(ctr - n*half); p2 = tuple(ctr + n*half)
            draw.line([p1, p2], fill=255, width=line_width)
    elif style == 'wavy':
        pts = []
        for frac in np.linspace(0, 1, max(16, int(length/2))):
            pts.append(tuple(f + frac*d + n*2.5*math_sin(frac*math.pi*10)))
        draw.line(pts, fill=255, width=line_width, joint='curve')
    else:
        offsets = [0] if bond.order == 1 else [-3, 3] if bond.order == 2 else [-4, 0, 4]
        for off in offsets:
            draw.line([tuple(f+n*off), tuple(l+n*off)], fill=255, width=line_width, joint='curve')
    arr = np.asarray(img)
    if scale != 1.0:
        new = (max(1, round(W*scale)), max(1, round(H*scale)))
        if resample_lanczos:
            small = img.resize(new, Image.LANCZOS)
        else:
            small = img.resize(new, Image.NEAREST)
        arr = np.asarray(small)
    mask = arr >= threshold  # ink pixels after antialias threshold (ink was 255 on 0 bg)
    return mask

import math
def math_sin(x): return math.sin(x)

def min_center_distance(maskA, maskB):
    """Min Euclidean distance between dark pixel centers of A and B (same grid)."""
    if not maskA.any() or not maskB.any():
        return None, None
    # distance from every pixel to nearest A pixel (in pixel units)
    dt = ndi.distance_transform_edt(~maskA)
    vals = dt[maskB]
    i = int(np.argmin(vals))
    ys, xs = np.where(maskB)
    return float(vals[i]), (int(xs[i]), int(ys[i]))

def pair_separation_report(graph, scale, threshold_rule=128):
    layers = {b.id: bond_layer(graph, b, scale=scale, threshold=threshold_rule) for b in graph.bonds}
    shape = next(iter(layers.values())).shape
    pairs = []
    for i, b1 in enumerate(graph.bonds):
        for b2 in graph.bonds[i+1:]:
            shared = bool(set((b1.a,b1.b)) & set((b2.a,b2.b)))
            if shared:
                continue
            d, at = min_center_distance(layers[b1.id], layers[b2.id])
            # merged? combined 8-connectivity between the two masks
            comb = layers[b1.id] | layers[b2.id]
            lab, n = ndi.label(comb, structure=np.ones((3,3)))
            # count components touching both layers
            touch_both = 0
            for k in range(1, n+1):
                comp = lab == k
                if (comp & layers[b1.id]).any() and (comp & layers[b2.id]).any():
                    touch_both += 1
            pairs.append({'pair': f'{b1.id}({b1.a}-{b1.b},{b1.style}) vs {b2.id}({b2.a}-{b2.b},{b2.style})',
                          'distance_px': None if d is None else round(d,3),
                          'merged_components': touch_both,
                          'a_pixels': int(layers[b1.id].sum()), 'b_pixels': int(layers[b2.id].sum())})
    return {'scale': scale, 'grid': list(shape[::-1]), 'pairs': sorted(pairs, key=lambda p: (p['distance_px'] is None, p['distance_px'] or 9e9))}

# Build candidate graphs by overriding styles/directions
def candidate_graph(name, overrides):
    """overrides: dict bond_id -> (a,b,style)"""
    raw = json.loads(json.dumps(plate_raw))
    for bid, (a,b,style) in overrides.items():
        for bd in raw['bonds']:
            if bd['id'] == bid:
                bd['a'], bd['b'], bd['style'] = a, b, style
    raw['title'] = name
    return Graph.read(raw)

candidates = {
 'M_plate_keep_both_old': {'b2': ('a1','a3','wedge'), 'b4': ('a3','a5','wedge')},
 'M_switch_a3_to_b3_solid': {'b2': ('a1','a3','wedge'), 'b4': ('a3','a5','plain'), 'b3': ('a3','a4','wedge')},
 'M_switch_a3_to_b3_hash': {'b2': ('a1','a3','wedge'), 'b4': ('a3','a5','plain'), 'b3': ('a3','a4','hashed')},
 'M_keep_O2_a1_to_b0_solid': {'b2': ('a1','a3','plain'), 'b0': ('a1','a0','wedge'), 'b4': ('a3','a5','wedge')},
}
for name, ov in candidates.items():
    g = candidate_graph(name, ov)
    print(f'\n########## {name} ##########')
    for scale, thr_req in [(1.0, card['plate']['original_size']['minimum_separation_px']),
                           (0.5, card['plate']['classroom_size']['minimum_separation_px'])]:
        rep = pair_separation_report(g, scale)
        print(f'-- scale={scale} grid={rep["grid"]} required_min={thr_req} --')
        for p in rep['pairs']:
            flag = 'PASS' if (p['distance_px'] is not None and p['distance_px'] >= thr_req and p['merged_components']==0) else 'FAIL/MERGE'
            print(f"   {flag:10s} d={p['distance_px']} merged={p['merged_components']} px=({p['a_pixels']},{p['b_pixels']})  {p['pair']}")
