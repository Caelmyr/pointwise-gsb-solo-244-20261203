"""Small ordinary paper drawings and transparent manual graph transcriptions."""
from pathlib import Path
import json
from .frame import from_upload

ASSETS=Path(__file__).resolve().parent.parent/'assets'/'demo'
DEMO_SOURCE='bondcanvas-normal-247-v1'
DEMO_NAMES=('lactic-source','asymmetric-triol-source')


def load_demo():
    frames=[]
    graphs=[]
    for i,name in enumerate(DEMO_NAMES):
        raw=json.loads((ASSETS/(name+'.json')).read_text())
        image=(ASSETS/(name+'.png')).read_bytes()
        metadata={'name':raw['title'],'captured_at':f'2026-11-23T12:{i:02d}:00+00:00',
                  'instrument':'Original procedural paper drawing','specimen_kind':'structure','specimen_part':'front',
                  'mm_per_pixel':1,'notes':'Synthetic printed diagram for graph editing, not a laboratory observation.'}
        frame=from_upload(image,metadata,synthetic=True,source_name=name+'.png')
        frames.append(frame)
        graphs.append(raw)
    return frames,graphs


def initialize(store):
    frames,graphs=load_demo()
    workspace=store.create_demo(DEMO_SOURCE,'Paper structure teaching set','Synthetic ordinary paper diagrams',frames)
    captures=store.list_captures(workspace['id'])
    by_name={capture.measurement.name:capture for capture in captures}
    existing=store.list_diagrams(workspace['id'])
    for raw in graphs:
        capture=by_name[raw['title']]
        if not any(item['capture_id']==capture.id for item in existing):
            store.create_diagram(workspace['id'],capture.id,raw)
    return workspace
