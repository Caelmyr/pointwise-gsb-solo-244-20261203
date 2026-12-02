"""Ordinary graph-editor commands; no molecule inference or automatic layout."""
from dataclasses import replace
import numpy as np
from .model import Graph,Atom,Bond,identity
from .geometry import chosen_atoms
from .topology import components
from .labels import parse_atom_label
from .values import InputError,mapping,sequence,text_value,integer,value_range,member


def align_atoms(graph,params):
    ids=chosen_atoms(graph,params)
    if len(ids)<2:
        raise InputError('Drawing alignment needs at least two selected atoms.')
    axis=member(params.get('axis','x'),('x','y'),'Alignment axis')
    mode=member(params.get('mode','mean'),('mean','minimum','maximum','first'),'Alignment anchor')
    index=0 if axis=='x' else 1
    atoms=graph.atom_map()
    values=[atoms[key].xy[index] for key in ids]
    coordinate=float(np.mean(values)) if mode=='mean' else min(values) if mode=='minimum' else max(values) if mode=='maximum' else values[0]
    positions={}
    for key in ids:
        xy=list(atoms[key].xy)
        xy[index]=coordinate
        positions[key]=xy
    return graph.with_positions(positions),{'atom_ids':ids,'axis':axis,'mode':mode,'coordinate':coordinate,
                                          'source_anchors_changed':False,'stereo_identity_checked':False}


def distribute_atoms(graph,params):
    ids=chosen_atoms(graph,params)
    if len(ids)<3:
        raise InputError('Even drawing spacing needs at least three selected atoms.')
    axis=member(params.get('axis','x'),('x','y'),'Distribution axis')
    index=0 if axis=='x' else 1
    atoms=graph.atom_map()
    order=sorted(ids,key=lambda key:(atoms[key].xy[index],key))
    low=atoms[order[0]].xy[index]
    high=atoms[order[-1]].xy[index]
    if high-low<1e-6:
        raise InputError('The selected first and last drawing positions coincide on this axis.')
    coordinates=np.linspace(low,high,len(order))
    positions={}
    for key,value in zip(order,coordinates):
        xy=list(atoms[key].xy)
        xy[index]=float(value)
        positions[key]=xy
    return graph.with_positions(positions),{'atom_order':order,'axis':axis,'spacing_px':(high-low)/(len(order)-1),
                                          'source_anchors_changed':False,'stereo_identity_checked':False}


def renumber(graph,params):
    mode=member(params.get('order','current'),('current','drawing','original'),'Manual ID order')
    prefix=text_value(params.get('prefix','a'),'Atom ID prefix',12)
    identity(prefix+'1','Atom prefix')
    atoms=list(graph.atoms)
    if mode=='drawing':
        atoms.sort(key=lambda a:(a.xy[1],a.xy[0],a.id))
    elif mode=='original':
        atoms.sort(key=lambda a:(a.source is None,(a.source or (1e6,1e6))[1],(a.source or (1e6,1e6))[0],a.id))
    mapping_ids={atom.id:prefix+str(i+1) for i,atom in enumerate(atoms)}
    changed=tuple(replace(atom,id=mapping_ids[atom.id]) for atom in atoms)
    bonds=tuple(replace(b,a=mapping_ids[b.a],b=mapping_ids[b.b]) for b in graph.bonds)
    graph=replace(graph,atoms=changed,bonds=bonds)
    return graph,{'atom_id_map':mapping_ids,'order':mode,'source_anchors_changed':False,
                  'note':'Editable ID renumbering only; this is not chemical canonicalization or reaction atom mapping.'}


def typed_atom(graph,params):
    key=identity(params.get('atom_id'),'Edited atom ID')
    atoms=graph.atom_map()
    if key not in atoms:
        raise InputError('The typed label edit needs an existing atom.')
    fields=parse_atom_label(params.get('text'))
    previous=atoms[key]
    updated=replace(previous,element=fields['element'],charge=fields['charge'],isotope=fields['isotope'],
                    hydrogens=fields['hydrogens'],label=fields['label'],
                    role='source-mark' if previous.source is not None else 'user-drawn')
    graph=replace(graph,atoms=tuple(updated if atom.id==key else atom for atom in graph.atoms))
    return graph,{'atom_id':key,'parsed_typed_fields':fields,'source_anchor_changed':False,
                  'note':'User typed the label. No claim that the original image was recognized automatically.'}


def set_bond_style(graph,params):
    ids=sequence(params.get('bond_ids'),'Selected bond IDs',1,len(graph.bonds))
    if len(set(ids))!=len(ids) or not set(ids)<=set(graph.bond_map()):
        raise InputError('Choose distinct existing bonds for a style change.')
    style=member(params.get('style','plain'),('plain','wedge','hashed','wavy'),'Bond drawing style')
    updated=[]
    for bond in graph.bonds:
        if bond.id not in ids:
            updated.append(bond)
            continue
        if style!='plain' and bond.order!=1:
            raise InputError('The basic drawing model reserves nonplain styles for single bonds.')
        updated.append(replace(bond,style=style))
    return replace(graph,bonds=tuple(updated)),{'bond_ids':list(ids),'style':style,'stereochemistry_assigned':False}


def reverse_bond_mark(graph,params):
    key=identity(params.get('bond_id'),'Reversed bond mark')
    bonds=graph.bond_map()
    if key not in bonds:
        raise InputError('The reversed bond is not in this drawing.')
    old=bonds[key]
    revised=replace(old,a=old.b,b=old.a,source_path=tuple(reversed(old.source_path)))
    graph=replace(graph,bonds=tuple(revised if b.id==key else b for b in graph.bonds))
    return graph,{'bond_id':key,'old_start_atom':old.a,'new_start_atom':old.b,
                  'warning':'This reverses the literal narrow end of a wedge/hash mark. It is an intentional drawing edit, not a chemically identity-preserving transform.'}


def snap_atoms(graph,params):
    ids=chosen_atoms(graph,params)
    pitch=value_range(params.get('pitch_px',10),'Drawing grid spacing',1,80)
    origin=sequence(params.get('origin',[0,0]),'Drawing grid origin',2,2)
    ox=value_range(origin[0],'Grid origin x',-2048,2048)
    oy=value_range(origin[1],'Grid origin y',-2048,2048)
    atoms=graph.atom_map()
    positions={}
    errors=[]
    for key in ids:
        x,y=atoms[key].xy
        px=ox+round((x-ox)/pitch)*pitch
        py=oy+round((y-oy)/pitch)*pitch
        positions[key]=[px,py]
        errors.append({'atom_id':key,'displacement_px':float(np.hypot(px-x,py-y))})
    return graph.with_positions(positions),{'atom_ids':ids,'pitch_px':pitch,'origin':[ox,oy],'displacements':errors,
                                          'source_anchors_changed':False,'stereo_identity_checked':False}


COMMANDS={'align':align_atoms,'distribute':distribute_atoms,'renumber':renumber,'typed-label':typed_atom,
          'bond-style':set_bond_style,'reverse-bond-mark':reverse_bond_mark,'snap':snap_atoms}


def editor_command(graph,command,params):
    if command not in COMMANDS:
        raise InputError('Choose align, distribute, renumber, typed-label, bond-style, reverse-bond-mark or snap.')
    result,report=COMMANDS[command](graph,mapping(params,'Drawing command settings'))
    # Run the public graph validator before any revision is committed.
    graph=Graph.read(result.payload())
    return graph,report


def component_documents(graph):
    groups=components(graph)
    result=[]
    for i,ids in enumerate(groups,1):
        selected=set(ids)
        child=replace(graph,title=graph.title+f' component {i}',atoms=tuple(a for a in graph.atoms if a.id in selected),
                      bonds=tuple(b for b in graph.bonds if b.a in selected and b.b in selected))
        result.append(child)
    return result
