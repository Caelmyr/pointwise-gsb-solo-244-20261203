"""Inspect stereo-paper-inputs images: sizes, dark pixels, support mask content."""
from PIL import Image
import numpy as np
import os, json, sys

D = '/workspace/data/stereo-paper-inputs'

def dark_mask(im, thr=128):
    a = np.asarray(im.convert('RGB'))
    return a, a.mean(axis=2) < thr

for fn in sorted(os.listdir(D)):
    if not fn.endswith('.png'):
        continue
    path = os.path.join(D, fn)
    im = Image.open(path)
    a = np.asarray(im.convert('RGB'))
    mean = a.mean(axis=2)
    dark = mean < 128
    ys, xs = np.where(dark)
    print(f"{fn:28s} size={im.size} mode={im.mode} dark={dark.sum():6d} "
          f"bbox=({xs.min() if len(xs) else -1},{ys.min() if len(ys) else -1})-"
          f"({xs.max() if len(xs) else -1},{ys.max() if len(ys) else -1}) "
          f"mean_min={mean.min():.1f}")
    # unique-ish colors among dark pixels
    if dark.sum():
        cols = a[dark]
        # sample most common colors
        uniq, cnt = np.unique(cols.reshape(-1, 3), axis=0, return_counts=True)
        order = np.argsort(-cnt)[:6]
        for i in order:
            print('     color', uniq[i].tolist(), cnt[i])

print('\n--- work-card cue point reads on each SUPPORT ---')
card = json.load(open(os.path.join(D, 'work-card.json')))
cues = card['return_paper']['nominations_by_narrow_end']
for cap in ['return-21', 'return-34', 'return-47', 'return-57', 'plate-11']:
    sup = os.path.join(D, f'{cap}-support.png')
    if not os.path.exists(sup):
        continue
    im = Image.open(sup).convert('RGB')
    a = np.asarray(im)
    print(f'\n[{cap}-support] size={im.size}')
    for center, spec in cues.items():
        ic = []
        for (x, y) in spec['ink_control_xy']:
            if y < a.shape[0] and x < a.shape[1]:
                m = a[y, x].mean()
                ic.append(([x, y], round(float(m), 1), bool(m < 128)))
        gt = []
        for (x, y) in spec['gap_test_xy']:
            if y < a.shape[0] and x < a.shape[1]:
                m = a[y, x].mean()
                gt.append(([x, y], round(float(m), 1), bool(m < 128)))
        print(f'  center {center} edge {spec["edge"]} narrow {spec["narrow_at"]}')
        print('    ink_ctrl:', ic)
        print('    gap_test:', gt)
