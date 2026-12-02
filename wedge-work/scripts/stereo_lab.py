"""Prototype stereo readback conventions + stroke separation metrics."""
import json, os, math
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

D = '/workspace/data/stereo-paper-inputs'
card = json.load(open(os.path.join(D, 'work-card.json')))
plate_raw = json.load(open(os.path.join(D, 'plate-11-graph.bcg')))
ret_raw = json.load(open(os.path.join(D, 'returns-graph.bcg')))
H, W = 292, 448

atoms = {a['id']: a for a in plate_raw['atoms']}
bonds = plate_raw['bonds']
adj = {a['id']: {} for a in plate_raw['atoms']}
for b in bonds:
    adj[b['a']][b['b']] = b
    adj[b['b']][b['a']] = b

# implicit H counts from valence (C with 3 single bonds -> 1 H; O with 1 ->1; N with 1 ->2)
def implicit_h(aid):
    a = atoms[aid]
    if a['element'] == 'C':
        return max(0, 4 - sum(1 for _ in adj[aid]))
    if a['element'] == 'O':
        return max(0, 2 - len(adj[aid]))
    if a['element'] == 'N':
        return max(0, 3 - len(adj[aid]))
    return 0

# ---------- CIP ranking (recursive atomic-number lists, single bonds only here) ----------
def cip_rank(center):
    """Return dict neighbor_id -> rank 1..4 (4 = implicit H). Handles this fixture."""
    # build expanded neighbor descriptor: directly attached atoms incl implicit H
    def shell(aid, exclude, depth=0):
        out = []
        for nid, b in adj[aid].items():
            if nid == exclude:
                continue
            el = atoms[nid]['element']
            out.append(el)
        h = implicit_h(aid)
        out += ['H'] * h
        return out
    # priorities among heavy neighbors by recursive comparison
    nbrs = list(adj[center].keys())
    # CIP key: tuple of atomic numbers at successive shells (BFS), sorted desc
    Z = {'H':1,'C':6,'N':7,'O':8}
    def key(aid):
        # BFS shells up to depth 3, returning flattened sorted lists per shell
        seen = {center}
        frontier = [aid]
        shells = []
        for depth in range(4):
            vals = []
            nxt = []
            for x in frontier:
                if x in atoms:
                    vals.append(Z[atoms[x]['element']])
                    for nid in adj[x]:
                        if nid not in seen and nid != center:
                            seen.add(nid); nxt.append(nid)
                else:
                    vals.append(Z[x])  # 'H' marker not used
            # add implicit H of each atom in frontier
            hvals = []
            for x in frontier:
                if x in atoms:
                    hvals += [1]*implicit_h(x)
            shells.append(tuple(sorted(vals+hvals, reverse=True)))
            frontier = nxt
            if not frontier:
                break
        return tuple(shells)
    ranked = sorted(nbrs, key=lambda n: (key(n),), reverse=True)
    ranks = {nid: i+1 for i, nid in enumerate(ranked)}
    # implicit H is lowest (rank 4) for these centers (one H each)
    hcount = implicit_h(center)
    return ranks, hcount, ranked

for c in ['a1','a3']:
    ranks, hc, ranked = cip_rank(c)
    print(f'center {c} ({atoms[c]["element"]}) implicit H={hc}')
    print('  CIP heavy order:', [(n, atoms[n]['element'], ranks[n]) for n in ranked])
    print('  rank map:', ranks, '-> H rank', len(ranked)+1)

# ---------- geometry vectors in world frame X=right, Y=up, Z=toward viewer ----------
def wvec(aid, center):
    x, y = atoms[aid]['xy']
    cx, cy = atoms[center]['xy']
    return np.array([x-cx, -(y-cy)], float)  # world XY

def readback(center, wedge_edge, style, narrow_at, model='centroid', depth=1.0, verbose=False):
    """Return 'R'/'S'/None from a depicted assignment.
    wedge_edge: (u,v) pair; style 'wedge'(solid) or 'hashed'; narrow_at: endpoint that is tip (==center expected)."""
    ranks, hc, ranked = cip_rank(center)
    rank_of = dict(ranks)
    h_rank = len(ranked)+1
    # determine z sign of wedged distal group
    u, v = wedge_edge
    if narrow_at == center:
        distal = v if u == center else u
        tip = center
    else:
        distal = center  # wedge tip elsewhere? not our case
    s = +1.0 if style == 'wedge' else -1.0
    # build 3D vectors per CIP rank
    vec = {}
    for nid, r in rank_of.items():
        xy = wvec(nid, center)
        z = s*depth if nid == distal else 0.0
        vec[r] = np.array([xy[0], xy[1], z])
    # H vector
    if hc:
        if model == 'hzaxis':
            vec[h_rank] = np.array([0.0, 0.0, -s*depth])
        elif model == 'centroid':
            # tetrahedral completion: negative sum of heavy vectors (scaled)
            h = -(sum(vec[r] for r in rank_of.values()))
            vec[h_rank] = h
        elif model == 'opposite-z-planar0':
            vec[h_rank] = np.array([0.0, 0.0, -s*depth])
        elif model == 'steering':
            # handled separately below
            pass
    if model == 'steering':
        # H assumed away for solid (s=+): viewer at +Z; read projected 1->2->3 orientation
        p1 = vec[1][:2]; p2 = vec[2][:2]; p3 = vec[3][:2]
        # signed orientation of 1->2->3 in world XY (Y up): positive = CCW
        orient = (p2[0]-p1[0])*(p3[1]-p1[1]) - (p2[1]-p1[1])*(p3[0]-p1[0])
        # CCW (orient>0) with 4 away => S ; CW => R
        base = 'S' if orient > 0 else 'R'
        if s < 0:  # hashed: wedged group away -> H toward => invert
            base = 'R' if base == 'S' else 'S'
        return base, {'orient': orient, 'model': model}
    # chiral volume D = det(rows (v1-v4),(v2-v4),(v3-v4)); calibrated D<0 -> R
    v4 = vec[h_rank]
    D = np.linalg.det(np.stack([vec[1]-v4, vec[2]-v4, vec[3]-v4]))
    conf = 'R' if D < 0 else 'S'
    return conf, {'D': D, 'model': model, 'vecs': {str(k): np.round(v,1).tolist() for k,v in vec.items()}}

# calibrate plate protected config
print('\n=== calibration: plate protected glyphs (truth a1=S,a3=R) ===')
for model in ['steering','hzaxis','centroid']:
    r1,info1 = readback('a1', ('a1','a3'), 'wedge', 'a1', model)
    r3,info3 = readback('a3', ('a3','a5'), 'wedge', 'a3', model)
    print(f'model={model:10s} plate a1 -> {r1} ({info1.get("D", info1.get("orient")):.1f}) | a3 -> {r3} ({info3.get("D", info1.get("orient")) if "D" in info3 else info3.get("orient"):.1f})')

# matrix for return configurations
print('\n=== readback matrix for all depicted return configs ===')
configs = {
 'r21':  {'a1':(('a1','a3'),'wedge','a1'), 'a3':(('a3','a4'),'wedge','a3')},
 'r34':  {'a1':(('a1','a3'),'wedge','a1'), 'a3':(('a3','a4'),'hashed','a3')},
 'r47':  {'a1':(('a1','a3'),'hashed','a1'),'a3':(('a3','a4'),'hashed','a3')},
 'r57':  {'a1':(('a1','a3'),'wedge','a1'), 'a3':(('a3','a4'),'wedge','a3')},
 'plate':{'a1':(('a1','a3'),'wedge','a1'), 'a3':(('a3','a5'),'wedge','a3')},
 # master candidates for a3 on b3 with each style
 'M-a3-b3-solid':  {'a1':(('a1','a3'),'wedge','a1'), 'a3':(('a3','a4'),'wedge','a3')},
 'M-a3-b3-hash':   {'a1':(('a1','a3'),'wedge','a1'), 'a3':(('a3','a4'),'hashed','a3')},
 'M-a3-b4-solid':  {'a1':(('a1','a3'),'wedge','a1'), 'a3':(('a3','a5'),'wedge','a3')},
 'M-a3-b4-hash':   {'a1':(('a1','a3'),'wedge','a1'), 'a3':(('a3','a5'),'hashed','a3')},
}
for model in ['steering','hzaxis','centroid']:
    print(f'\n--- model {model} ---')
    for name, cc in configs.items():
        out = []
        for c in ['a1','a3']:
            conf, info = readback(c, *cc[c], model)
            val = info.get('D', info.get('orient'))
            out.append(f'{c}={conf}({val:+.0f})')
        print(f'  {name:16s} ' + '  '.join(out) + f'   combo=({readback("a1",*cc["a1"],model)[0]},{readback("a3",*cc["a3"],model)[0]})')
