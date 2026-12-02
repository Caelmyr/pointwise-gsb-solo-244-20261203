"""Original byte re-decode and current graph source-binding checks."""
from io import BytesIO
from hashlib import sha256
import numpy as np
from PIL import Image
from .frame import from_upload
from .model import Graph
from .values import InputError


def media_info(data):
    if data is None:
        return None
    with Image.open(BytesIO(data)) as image:
        return {'format':image.format,'mode':image.mode,'width':image.width,'height':image.height,
                'frames':getattr(image,'n_frames',1),'bytes':len(data),'sha256':sha256(data).hexdigest()}


def original_inventory(frame):
    if frame.original is None:
        raise InputError('Retained original bytes are required for independent source re-decode.')
    decoded=from_upload(frame.original,frame.metadata.payload(),frame.support_original,
                        source_name=frame.metadata.original_name,support_name=frame.metadata.support_name,
                        synthetic=frame.metadata.synthetic)
    original=media_info(frame.original)
    mask=media_info(frame.support_original)
    checks={'same_original_digest':original['sha256']==frame.metadata.original_sha256,
            'same_support_digest':(mask['sha256'] if mask else None)==frame.metadata.support_sha256,
            'same_rgb':bool(np.array_equal(decoded.rgb,frame.rgb)),
            'same_support':bool(np.array_equal(decoded.valid,frame.valid))}
    return {'original':original,'independent_support':mask,'decoded_shape':list(frame.shape),
            'checks':checks,'verified':all(checks.values()),'synthetic':frame.metadata.synthetic,
            'note':'Original image identity is checked independently of every manual atom or bond assignment.'}


def graph_inventory(frame,graph):
    original=original_inventory(frame)
    graph=Graph.read(graph.payload(),frame)
    outside=[]
    observed=[]
    missing=[]
    new=[]
    for atom in graph.atoms:
        if atom.source is None:
            new.append(atom.id)
            continue
        x,y=atom.source
        ix,iy=int(round(x)),int(round(y))
        if not 0<=ix<frame.shape[1] or not 0<=iy<frame.shape[0]:
            outside.append(atom.id)
        elif frame.valid[iy,ix]:
            observed.append(atom.id)
        else:
            missing.append(atom.id)
    return {'original_inventory':original,'graph_fingerprint':graph.fingerprint(),'original_sha256':graph.original_sha256,
            'source_anchor_atoms':observed,'unobserved_anchor_atoms':missing,'outside_anchor_atoms':outside,
            'atoms_without_original_anchor':new,'source_bound':original['verified'] and not outside,
            'scope':'Byte/coordinate/source-support integrity only; manual element/bond assignments are not certified by a successful inventory check.'}
