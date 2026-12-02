"""Measured drawing angles and ring areas, never molecular 3D geometry."""
from itertools import combinations
from math import atan2,degrees
import numpy as np
from .geometry import transform,segment_crossing
from .topology import fundamental_cycles,components
from .values import InputError,value_range


def local_angles(graph):
    atoms=graph.atom_map()
    adjacency=graph.adjacency()
    rows=[]
    for center in graph.atoms:
        for first,last in combinations(sorted(adjacency[center.id]),2):
            a=np.asarray(atoms[first].xy)-center.xy
            b=np.asarray(atoms[last].xy)-center.xy
            na=float(np.linalg.norm(a))
            nb=float(np.linalg.norm(b))
            if min(na,nb)<1e-9:
                rows.append({'center_atom':center.id,'first_atom':first,'second_atom':last,'angle_deg':None,'reason':'Coincident drawing points.'})
                continue
            angle=float(np.degrees(np.arccos(np.clip(np.dot(a,b)/(na*nb),-1,1))))
            rows.append({'center_atom':center.id,'first_atom':first,'second_atom':last,'angle_deg':angle,
                         'first_length_px':na,'second_length_px':nb})
    return rows


def ring_geometry(graph):
    atoms=graph.atom_map()
    cycles,rank=fundamental_cycles(graph)
    rows=[]
    for cycle in cycles:
        coordinates=np.asarray([atoms[key].xy for key in cycle['atoms']],dtype=float)
        shifted=np.roll(coordinates,-1,axis=0)
        signed=.5*float(np.sum(coordinates[:,0]*shifted[:,1]-shifted[:,0]*coordinates[:,1]))
        distances=np.linalg.norm(shifted-coordinates,axis=1)
        crossing=[]
        n=len(coordinates)
        for i in range(n):
            for j in range(i+2,n):
                if i==0 and j==n-1:
                    continue
                point=segment_crossing(coordinates[i],coordinates[(i+1)%n],coordinates[j],coordinates[(j+1)%n])
                if point is not None:
                    crossing.append({'first_edge_index':i,'second_edge_index':j,'drawing_xy':point})
        rows.append({'atom_ids':cycle['atoms'],'bond_ids':cycle['bonds'],'signed_area_px2':signed,
                     'absolute_area_px2':abs(signed),'perimeter_px':float(distances.sum()),
                     'edge_length_range_px':[float(distances.min()),float(distances.max())],
                     'self_crossings':crossing,'drawing_centroid':coordinates.mean(axis=0).tolist()})
    return {'fundamental_cycle_rank':rank,'cycles':rows,
            'scope':'Areas and angles of the chosen 2D drawing cycle basis, not real ring size, conformation or aromaticity.'}


def source_displacements(graph):
    rows=[]
    for atom in graph.atoms:
        if atom.source is None:
            continue
        difference=np.asarray(atom.xy)-atom.source
        rows.append({'atom_id':atom.id,'original_xy':list(atom.source),'drawing_xy':list(atom.xy),
                     'displacement_px':float(np.linalg.norm(difference)),'dx_px':float(difference[0]),'dy_px':float(difference[1])})
    return rows


def normalize_bond_scale(graph,params):
    atoms=graph.atom_map()
    lengths=[float(np.linalg.norm(np.asarray(atoms[b.a].xy)-atoms[b.b].xy)) for b in graph.bonds]
    valid=[x for x in lengths if x>1e-6]
    if not valid:
        raise InputError('At least one nonzero drawn bond is required to normalize the picture scale.')
    target=value_range(params.get('target_bond_px',45),'Target median drawing bond length',8,150)
    median=float(np.median(valid))
    factor=target/median
    result,report=transform(graph,{'scale':factor})
    report.update({'old_median_bond_px':median,'new_median_bond_px':target,'physical_bond_length_inferred':False,
                   'note':'Uniform depiction scaling, leaving original pixel anchors unchanged.'})
    return result,report


def drawing_metrics(graph):
    return {'local_bond_angles':local_angles(graph),'cycle_geometry':ring_geometry(graph),
            'source_to_drawing_displacements':source_displacements(graph),
            'stereochemistry_assigned':False,'scope':'Editable page geometry only; angle or signed 2D area is not an absolute stereochemical assignment.'}
