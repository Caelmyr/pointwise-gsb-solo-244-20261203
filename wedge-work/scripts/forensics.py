"""Forensic pixel analysis of stereo-paper-inputs (teaching fixtures)."""
from PIL import Image, ImageDraw
import numpy as np
from scipy import ndimage as ndi
import os, json, sys

D = '/workspace/data/stereo-paper-inputs'
OUT = '/workspace/wedge-work/out'
os.makedirs(OUT, exist_ok=True)

def load_rgb(name):
    return np.asarray(Image.open(os.path.join(D, name)).convert('RGB'))

def stroke_mask(rgb):
    """Navy/neutral dark stroke ink, excluding red OH and blue NH2 labels."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    # core stroke color (38,44,53); antialiasing blends toward paper (250,248,240)
    navy = (r < 150) & (g < 155) & (b < 170) & ~((r > 120) & (g < 110))  # exclude red
    # exclude colored blue label cores (b high relative and strong blue)
    blue_label = (b > 120) & (b - r > 45) & (g < 140)
    return navy & ~blue_label

def components(mask, min_area=8):
    lab, n = ndi.label(mask)
    rows = []
    for i in range(1, n + 1):
        ys, xs = np.where(lab == i)
        area = len(xs)
        if area < min_area:
            continue
        rows.append(dict(id=i, area=int(area), x0=int(xs.min()), y0=int(ys.min()),
                         x1=int(xs.max()), y1=int(ys.max()),
                         cx=round(float(xs.mean()), 1), cy=round(float(ys.mean()), 1)))
    return lab, rows

cards = json.load(open(os.path.join(D, 'work-card.json')))

# ---------- 1. crops of fiducial zone + wedge regions, upscaled ----------
for cap in ['plate-11', 'return-21', 'return-34', 'return-47', 'return-57']:
    im = Image.open(os.path.join(D, f'{cap}.png')).convert('RGB')
    crop = im.crop((0, 0, 110, 45)).resize((440, 180), Image.NEAREST)
    crop.save(os.path.join(OUT, f'{cap}-fiducials.png'))
    # top apex region plate
    if cap == 'plate-11':
        c2 = im.crop((140, 40, 330, 200)).resize((760, 640), Image.NEAREST)
        c2.save(os.path.join(OUT, f'{cap}-apex-wedges.png'))
    c3 = im.crop((280, 150, 380, 250)).resize((500, 500), Image.NEAREST)
    c3.save(os.path.join(OUT, f'{cap}-a3region.png'))

# support r57 visualization
sup = Image.open(os.path.join(D, 'return-57-support.png')).convert('L')
sa = np.asarray(sup)
mask = sa < 128
ys, xs = np.where(mask)
print('r57 support black bbox', xs.min(), ys.min(), xs.max(), ys.max(), 'count', mask.sum())
sup.crop((xs.min()-5, ys.min()-5, xs.max()+6, ys.max()+6)).resize(
    ((xs.max()-xs.min()+11)*6, (ys.max()-ys.min()+11)*6), Image.NEAREST).save(
    os.path.join(OUT, 'return-57-support-shape.png'))
# ASCII shape of r57 support downsampled
sub = mask[ys.min():ys.max()+1, xs.min():xs.max()+1]
for row in sub[::2]:
    print(''.join('#' if v else '.' for v in row[::2]))

# ---------- 2. component analysis of stroke masks ----------
print('\n=== connected stroke components (navy mask, fiducial zone removed) ===')
comp_report = {}
for cap in ['plate-11', 'return-21', 'return-34', 'return-47', 'return-57']:
    rgb = load_rgb(f'{cap}.png')
    m = stroke_mask(rgb)
    m[:38, :100] = False  # fiducial dots
    lab, rows = components(m)
    comp_report[cap] = rows
    print(f'\n[{cap}] components={len(rows)}')
    for r in sorted(rows, key=lambda r: -r['area']):
        print(f"  #{r['id']:2d} area={r['area']:5d} bbox=({r['x0']},{r['y0']})-({r['x1']},{r['y1']}) centroid=({r['cx']},{r['cy']})")

# ---------- 3. pixel diff r21 vs r57 ----------
a21 = load_rgb('return-21.png').astype(int)
a57 = load_rgb('return-57.png').astype(int)
diff = np.abs(a21 - a57).sum(axis=2)
ys, xs = np.where(diff > 30)
print('\n=== r21 vs r57 strong diff pixels ===', len(xs))
if len(xs):
    print('bbox', xs.min(), ys.min(), xs.max(), ys.max())
    for y, x in zip(ys[:50], xs[:50]):
        print(f'  ({x},{y}) r21={a21[y,x].tolist()} r57={a57[y,x].tolist()} diff={diff[y,x]}')
    # save diff visualization
    dv = np.zeros((292, 448, 3), dtype=np.uint8)
    dv[diff > 30] = [255, 0, 0]
    Image.fromarray(dv).crop((120, 140, 380, 250)).resize((780, 330), Image.NEAREST).save(
        os.path.join(OUT, 'r21-vs-r57-diff.png'))

# ---------- 4. wedge width profiles along nominated edges (photo navy mask) ----------
def width_profile(mask, p0, p1, fractions=(0.05,0.15,0.25,0.35,0.45,0.55,0.65,0.75,0.85,0.95)):
    p0 = np.array(p0, float); p1 = np.array(p1, float)
    d = p1 - p0; L = np.linalg.norm(d); u = d/L; n = np.array([-u[1], u[0]])
    H, W = mask.shape
    out = []
    for f in fractions:
        c = p0 + f*d
        # scan along normal both directions until no mask; measure contiguous run around center
        hits = []
        for k in range(-25, 26):
            q = c + n*k
            x, y = int(round(q[0])), int(round(q[1]))
            hits.append(mask[y, x] if 0 <= x < W and 0 <= y < H else False)
        ks = [k for k, v in zip(range(-25, 26), hits) if v]
        if ks:
            # contiguous runs
            runs = []
            start = prev = ks[0]
            for k in ks[1:]:
                if k == prev + 1: prev = k
                else: runs.append((start, prev)); start = prev = k
            runs.append((start, prev))
            longest = max(runs, key=lambda r: r[1]-r[0])
            out.append((round(f,2), longest[1]-longest[0]+1, runs))
        else:
            out.append((round(f,2), 0, []))
    return out

graphs = {
    'plate-11': json.load(open(os.path.join(D, 'plate-11-graph.bcg'))),
    'returns': json.load(open(os.path.join(D, 'returns-graph.bcg'))),
}
pos = {a['id']: a['xy'] for a in graphs['plate-11']['atoms']}
print('\n=== wedge width profiles (photo navy mask, px along normal) ===')
edges = {
    'plate b2 a1->a3 (narrow declared a1)': ('plate-11', pos['a1'], pos['a3']),
    'plate b4 a3->a5 (narrow declared a3)': ('plate-11', pos['a3'], pos['a5']),
    'ret b2 a1->a3': ('return-21', pos['a1'], pos['a3']),
    'ret b3 a3->a4': ('return-21', pos['a3'], pos['a4']),
    'r34 b3 a3->a4': ('return-34', pos['a3'], pos['a4']),
    'r47 b2 a1->a3': ('return-47', pos['a1'], pos['a3']),
    'r47 b3 a3->a4': ('return-47', pos['a3'], pos['a4']),
    'r57 b3 a3->a4': ('return-57', pos['a3'], pos['a4']),
}
masks = {cap: stroke_mask(load_rgb(f'{cap}.png')) for cap in ['plate-11','return-21','return-34','return-47','return-57']}
for name, (cap, p0, p1) in edges.items():
    prof = width_profile(masks[cap], p0, p1)
    print(f'\n{name}:')
    for f, w, runs in prof:
        print(f'   f={f:<5} width={w:2d} runs={runs}')

# ---------- 5. cue sampling on photo navy + raw mean + support ----------
print('\n=== cue readings: photo navy / photo mean-dark / support dark ===')
cues = cards['return_paper']['nominations_by_narrow_end']
for cap in ['plate-11','return-21','return-34','return-47','return-57']:
    rgb = load_rgb(f'{cap}.png')
    navy = masks[cap]
    sup_path = os.path.join(D, f'{cap}-support.png')
    sup = np.asarray(Image.open(sup_path).convert('L')) if os.path.exists(sup_path) else None
    print(f'\n[{cap}]')
    for center, spec in cues.items():
        def read(points):
            res = []
            for x, y in points:
                pm = float(rgb[y, x].mean())
                nv = bool(navy[y, x])
                sd = bool(sup[y, x] < 128) if sup is not None else None
                res.append(([x,y], round(pm,1), nv, sd))
            return res
        ic = read(spec['ink_control_xy']); gt = read(spec['gap_test_xy'])
        print(f'  {center} ink_ctrl(photoMean,navy,supDark): {ic}')
        print(f'  {center} gap_test : {gt}')

# save component-overlay visualization for plate
rgb = load_rgb('plate-11.png').copy()
lab, rows = components(stroke_mask(rgb))
palette = [(255,0,0),(0,200,0),(0,80,255),(255,0,255),(255,140,0),(0,200,200),(120,0,255)]
vis = rgb.copy()
for i, r in enumerate(sorted(rows, key=lambda r:-r['area'])[:7]):
    vis[lab == r['id']] = palette[i % len(palette)]
Image.fromarray(vis).save(os.path.join(OUT, 'plate-components.png'))
print('\nsaved visualizations to', OUT)
