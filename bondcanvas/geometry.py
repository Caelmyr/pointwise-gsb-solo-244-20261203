"""Editable drawing geometry stays separate from original image anchors."""
from dataclasses import replace
from math import atan2,cos,sin,pi
import numpy as np
from PIL import ImageFont
from .chemistry import atom_display,atom_valence
from .model import coordinate
from .values import InputError,value_range,integer,sequence,member,mapping


def font_for(size):
    return ImageFont.load_default(size=integer(size,'Atom label font size',10,40))


def bounds_for_atom(atom,state,size=20,carbon_labels=False):
    text=atom_display(atom,state,carbon_labels=carbon_labels)
    if not text:
        return None
    font=font_for(size)
    box=font.getbbox(text)
    width=box[2]-box[0]
    height=box[3]-box[1]
    x,y=atom.xy
    return {'atom_id':atom.id,'text':text,'left':x-width/2-3,'top':y-height/2-3,
            'right':x+width/2+3,'bottom':y+height/2+3,'width':width+6,'height':height+6,
            'font_bbox':list(box)}


def label_boxes(graph,params=None):
    params=params or {}
    size=integer(params.get('font_size',20),'Atom label font size',10,40)
    show=bool(params.get('carbon_labels',False))
    adjacency=graph.adjacency()
    output=[]
    for atom in graph.atoms:
        state=atom_valence(atom,adjacency)
        box=bounds_for_atom(atom,state,size,show)
        if box is not None:
            output.append(box)
    return output


def intersection_area(first,second):
    width=max(0,min(first['right'],second['right'])-max(first['left'],second['left']))
    height=max(0,min(first['bottom'],second['bottom'])-max(first['top'],second['top']))
    return width*height


def point_in_box(point,box,margin=0):
    x,y=point
    return box['left']-margin<=x<=box['right']+margin and box['top']-margin<=y<=box['bottom']+margin


def clip_ends(first,second,first_box=None,second_box=None,padding=3):
    a=np.asarray(first,dtype=float)
    b=np.asarray(second,dtype=float)
    delta=b-a
    length=float(np.linalg.norm(delta))
    if length<1e-9:
        return a,b
    direction=delta/length
    def exit_distance(start,sign,box):
        if box is None:
            return 0
        d=direction*sign
        candidates=[]
        for axis,low,high in ((0,box['left']-padding,box['right']+padding),(1,box['top']-padding,box['bottom']+padding)):
            if abs(d[axis])>1e-10:
                border=high if d[axis]>0 else low
                value=(border-start[axis])/d[axis]
                if value>=0:
                    candidates.append(value)
        return min(candidates) if candidates else 0
    da=exit_distance(a,1,first_box)
    db=exit_distance(b,-1,second_box)
    if da+db>=length-1:
        return (a+b)/2,(a+b)/2
    return a+direction*da,b-direction*db


def cross(first,second):
    return float(first[0]*second[1]-first[1]*second[0])


def segment_crossing(a,b,c,d):
    a=np.asarray(a,dtype=float)
    b=np.asarray(b,dtype=float)
    c=np.asarray(c,dtype=float)
    d=np.asarray(d,dtype=float)
    r=b-a
    s=d-c
    denominator=cross(r,s)
    if abs(denominator)<1e-10:
        return None
    t=cross(c-a,s)/denominator
    u=cross(c-a,r)/denominator
    if 1e-8<t<1-1e-8 and 1e-8<u<1-1e-8:
        return (a+t*r).tolist()
    return None


def point_segment_distance(point,a,b):
    p=np.asarray(point,dtype=float)
    first=np.asarray(a,dtype=float)
    last=np.asarray(b,dtype=float)
    delta=last-first
    norm=float(np.dot(delta,delta))
    if norm<1e-12:
        return float(np.linalg.norm(p-first)),0,first.tolist()
    fraction=float(np.clip(np.dot(p-first,delta)/norm,0,1))
    nearest=first+fraction*delta
    return float(np.linalg.norm(p-nearest)),fraction,nearest.tolist()


def segment_box_intersections(a,b,box):
    corners=[(box['left'],box['top']),(box['right'],box['top']),
             (box['right'],box['bottom']),(box['left'],box['bottom'])]
    if point_in_box(a,box) or point_in_box(b,box):
        return True
    return any(segment_crossing(a,b,corners[i],corners[(i+1)%4]) is not None for i in range(4))


def geometry_report(graph,params=None):
    params=params or {}
    atoms=graph.atom_map()
    boxes=label_boxes(graph,params)
    by_atom={b['atom_id']:b for b in boxes}
    overlap=[]
    for i,first in enumerate(boxes):
        for second in boxes[i+1:]:
            area=intersection_area(first,second)
            if area>0:
                overlap.append({'first_atom':first['atom_id'],'second_atom':second['atom_id'],'overlap_px2':area})
    crossings=[]
    for i,bond in enumerate(graph.bonds):
        a,b=atoms[bond.a].xy,atoms[bond.b].xy
        for other in graph.bonds[i+1:]:
            if {bond.a,bond.b}&{other.a,other.b}:
                continue
            c,d=atoms[other.a].xy,atoms[other.b].xy
            point=segment_crossing(a,b,c,d)
            if point is not None:
                crossings.append({'first_bond':bond.id,'second_bond':other.id,'drawing_xy':point,
                                  'connected_in_graph':False})
    label_hits=[]
    lengths=[]
    short=[]
    minimum=value_range(params.get('minimum_bond_px',12),'Minimum drawn bond length',1,80)
    for bond in graph.bonds:
        first=atoms[bond.a].xy
        second=atoms[bond.b].xy
        length=float(np.linalg.norm(np.asarray(second)-first))
        lengths.append({'bond_id':bond.id,'length_px':length})
        if length<minimum:
            short.append(bond.id)
        a,b=clip_ends(first,second,by_atom.get(bond.a),by_atom.get(bond.b))
        for box in boxes:
            if box['atom_id'] not in (bond.a,bond.b) and segment_box_intersections(a,b,box):
                label_hits.append({'bond_id':bond.id,'atom_id':box['atom_id']})
    outside=[a.id for a in graph.atoms if not (0<=a.xy[0]<graph.shape[1] and 0<=a.xy[1]<graph.shape[0])]
    duplicates=[]
    for i,a in enumerate(graph.atoms):
        for b in graph.atoms[i+1:]:
            if np.linalg.norm(np.asarray(a.xy)-b.xy)<2:
                duplicates.append([a.id,b.id])
    return {'label_boxes':boxes,'overlapping_labels':overlap,'unjoined_bond_crossings':crossings,
            'bonds_through_other_labels':label_hits,'bond_lengths':lengths,'short_bond_ids':short,
            'atom_ids_outside_original_canvas':outside,'coincident_distinct_atoms':duplicates,
            'scope':'Drawing geometry only. A crossing does not add a chemical bond, and a visible wedge is not an assigned CIP label.'}


def chosen_atoms(graph,params):
    values=params.get('atom_ids')
    if values is None:
        return [a.id for a in graph.atoms]
    ids=sequence(values,'Selected atom IDs',1,len(graph.atoms))
    if len(set(ids))!=len(ids) or not set(ids)<=set(graph.atom_map()):
        raise InputError('Choose distinct existing atom IDs.')
    return list(ids)


def transform(graph,params):
    p=mapping(params,'Editable graph transform')
    ids=chosen_atoms(graph,p)
    atoms=graph.atom_map()
    if not ids:
        raise InputError('Add atom marks before applying a drawing transform.')
    center=p.get('center')
    if center is None:
        center=np.mean([atoms[key].xy for key in ids],axis=0)
    else:
        center=np.asarray(coordinate(center,'Drawing transform center',graph.shape,outside=True))
    degrees=value_range(p.get('rotation_deg',0),'Drawing rotation',-360,360)
    theta=degrees*pi/180
    scale=value_range(p.get('scale',1),'Positive uniform drawing scale',.1,10)
    delta=sequence(p.get('translation',[0,0]),'Drawing translation',2,2)
    shift=np.asarray([value_range(x,'Drawing translation',-2048,2048) for x in delta])
    matrix=scale*np.asarray([[cos(theta),-sin(theta)],[sin(theta),cos(theta)]])
    positions={key:(center+matrix@(np.asarray(atoms[key].xy)-center)+shift).tolist() for key in ids}
    result=graph.with_positions(positions)
    return result,{'selected_atom_ids':ids,'center':center.tolist(),'rotation_deg':degrees,'scale':scale,
                   'translation':shift.tolist(),'original_anchors_changed':False,
                   'note':'Proper in-plane drawing transform only. General chemical stereochemistry is not inferred.'}


def pick(graph,x,y,tolerance=14):
    p=np.array([x,y],dtype=float)
    atom_hits=[]
    for atom in graph.atoms:
        distance=float(np.linalg.norm(p-np.asarray(atom.xy)))
        if distance<=tolerance:
            atom_hits.append({'kind':'atom','id':atom.id,'distance_px':distance,'source':list(atom.source) if atom.source else None,
                              'role':atom.role,'element':atom.element,'isotope':atom.isotope,'charge':atom.charge})
    if atom_hits:
        return min(atom_hits,key=lambda row:(row['distance_px'],row['id']))
    atoms=graph.atom_map()
    bonds=[]
    for bond in graph.bonds:
        distance,fraction,nearest=point_segment_distance(p,atoms[bond.a].xy,atoms[bond.b].xy)
        if distance<=max(4,tolerance*.4):
            bonds.append({'kind':'bond','id':bond.id,'distance_px':distance,'fraction':fraction,
                          'nearest_drawing_xy':nearest,'source_path':[list(v) for v in bond.source_path],
                          'original_endpoint_anchors':[list(atoms[k].source) if atoms[k].source else None for k in (bond.a,bond.b)],
                          'order':bond.order,'style':bond.style,'a':bond.a,'b':bond.b})
    if bonds:
        return min(bonds,key=lambda row:(row['distance_px'],row['id']))
    return {'kind':'background','drawing_xy':[float(x),float(y)]}


def extent(graph,params=None):
    boxes=label_boxes(graph,params)
    xs=[a.xy[0] for a in graph.atoms]
    ys=[a.xy[1] for a in graph.atoms]
    for box in boxes:
        xs.extend([box['left'],box['right']])
        ys.extend([box['top'],box['bottom']])
    if not xs:
        return {'left':0.,'top':0.,'right':float(graph.shape[1]),'bottom':float(graph.shape[0])}
    return {'left':float(min(xs)-12),'top':float(min(ys)-12),
            'right':float(max(xs)+12),'bottom':float(max(ys)+12)}
