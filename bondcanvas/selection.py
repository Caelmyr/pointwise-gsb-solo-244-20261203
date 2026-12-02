"""Manual geometric selection of explicit marks in editable or original coordinates."""
from math import hypot
from .values import InputError,sequence,mapping,value_range,member,boolean
from .model import coordinate


def cross(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def on_segment(p,a,b):
    return abs(cross(a,b,p))<=1e-8 and min(a[0],b[0])-1e-8<=p[0]<=max(a[0],b[0])+1e-8 and min(a[1],b[1])-1e-8<=p[1]<=max(a[1],b[1])+1e-8


def intersects(a,b,c,d):
    for p,x,y in ((a,c,d),(b,c,d),(c,a,b),(d,a,b)):
        if on_segment(p,x,y):
            return True
    return (cross(a,b,c)>0)!=(cross(a,b,d)>0) and (cross(c,d,a)>0)!=(cross(c,d,b)>0)


def polygon_area(points):
    return sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(points,points[1:]+points[:1]))/2


def read_polygon(raw,shape):
    points=[coordinate(p,'Selection polygon point',shape,outside=True) for p in sequence(raw,'Selection polygon',3,32)]
    if points[0]==points[-1]:
        points.pop()
    if len(points)<3:
        raise InputError('A selection polygon needs three distinct corners.')
    if len(set(points))!=len(points):
        raise InputError('Selection polygon vertices must not repeat.')
    if abs(polygon_area(points))<1:
        raise InputError('The selection polygon has negligible area.')
    edges=list(zip(points,points[1:]+points[:1]))
    for i,(a,b) in enumerate(edges):
        for j,(c,d) in enumerate(edges):
            if j<=i or j==i+1 or (i==0 and j==len(edges)-1):
                continue
            if intersects(a,b,c,d):
                raise InputError('Use one simple selection polygon without crossed edges.')
    return points


def inside(point,polygon):
    edges=list(zip(polygon,polygon[1:]+polygon[:1]))
    if any(on_segment(point,a,b) for a,b in edges):
        return True
    x,y=point
    parity=False
    for a,b in edges:
        if (a[1]>y)!=(b[1]>y):
            intersection=a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1])
            if intersection>x:
                parity=not parity
    return parity


def segment_hits_polygon(a,b,polygon):
    if inside(a,polygon) or inside(b,polygon):
        return True
    return any(intersects(a,b,c,d) for c,d in zip(polygon,polygon[1:]+polygon[:1]))


def select_marks(graph,raw):
    params=mapping(raw,'Manual mark selection')
    space=member(params.get('space','drawing'),('drawing','original'),'Selection coordinate space')
    mode=member(params.get('bond_mode','both-atoms'),('both-atoms','touching'),'Bond selection rule')
    polygon=read_polygon(params.get('polygon'),graph.shape)
    selected=[]
    missing=[]
    positions={}
    for atom in graph.atoms:
        position=atom.xy if space=='drawing' else atom.source
        if position is None:
            missing.append(atom.id)
        else:
            positions[atom.id]=position
            if inside(position,polygon):
                selected.append(atom.id)
    chosen=set(selected)
    bonds=[]
    crossing=[]
    for bond in graph.bonds:
        both=bond.a in chosen and bond.b in chosen
        a,b=positions.get(bond.a),positions.get(bond.b)
        if mode=='both-atoms':
            include=both
        else:
            include=a is not None and b is not None and segment_hits_polygon(a,b,polygon)
        if include:
            bonds.append(bond.id)
        if (bond.a in chosen)!=(bond.b in chosen):
            crossing.append(bond.id)
    subgraph=graph.subset(selected).payload() if selected else None
    return {'space':space,'polygon':polygon,'bond_mode':mode,'atom_ids':selected,'bond_ids':bonds,
            'selection_boundary_bonds':crossing,'atoms_without_coordinates':missing,'induced_query_graph':subgraph,
            'note':'Selection acts on declared atom centers and bond centerlines. No ink segmentation, bond completion, or hydrogen capping is inferred.'}


def selection_distances(graph,raw):
    params=mapping(raw,'Manual distance measurement')
    space=member(params.get('space','drawing'),('drawing','original'),'Distance coordinate space')
    ids=sequence(params.get('atom_ids'),'Distance atom IDs',2,32)
    if len(set(ids))!=len(ids):
        raise InputError('Choose each distance-measurement atom once.')
    atoms=graph.atom_map()
    if set(ids)-atoms.keys():
        raise InputError('A measured atom is absent from this graph.')
    positions={}
    for key in ids:
        point=atoms[key].xy if space=='drawing' else atoms[key].source
        if point is None:
            raise InputError('A measured atom has no original image anchor.')
        positions[key]=point
    rows=[]
    for i,a in enumerate(ids):
        for b in ids[i+1:]:
            pa,pb=positions[a],positions[b]
            rows.append({'a':a,'b':b,'delta_x':pb[0]-pa[0],'delta_y':pb[1]-pa[1],
                         'distance_pixels':hypot(pb[0]-pa[0],pb[1]-pa[1]),'declared_bond':b in graph.adjacency()[a]})
    return {'space':space,'atom_ids':ids,'pairs':rows,
            'scope':'Two-dimensional drawing/original pixel distances, not physical molecular distances or inferred 3D geometry.'}


def expand_selection(graph,raw):
    params=mapping(raw,'Connected manual selection')
    seeds=sequence(params.get('atom_ids'),'Selection seeds',1,120)
    if len(set(seeds))!=len(seeds):
        raise InputError('Choose each seed atom once.')
    adjacency=graph.adjacency()
    if set(seeds)-adjacency.keys():
        raise InputError('A seed atom is not in this drawing.')
    mode=member(params.get('mode','one-bond'),('one-bond','component','shortest-connection'),'Selection expansion mode')
    chosen=set(seeds)
    paths=[]
    if mode=='one-bond':
        for key in seeds:
            chosen.update(adjacency[key])
    elif mode=='component':
        queue=list(seeds)
        while queue:
            here=queue.pop(0)
            for key in adjacency[here]:
                if key not in chosen:
                    chosen.add(key)
                    queue.append(key)
    else:
        if len(seeds)!=2:
            raise InputError('A shortest connection needs exactly two seed atoms.')
        queue=[seeds[0]]
        parent={seeds[0]:None}
        while queue and seeds[1] not in parent:
            here=queue.pop(0)
            for key in sorted(adjacency[here]):
                if key not in parent:
                    parent[key]=here
                    queue.append(key)
        if seeds[1] in parent:
            path=[]
            here=seeds[1]
            while here is not None:
                path.append(here)
                here=parent[here]
            path.reverse()
            chosen.update(path)
            paths.append(path)
    ids=[atom.id for atom in graph.atoms if atom.id in chosen]
    bonds=[bond.id for bond in graph.bonds if bond.a in chosen and bond.b in chosen]
    boundary=[bond.id for bond in graph.bonds if (bond.a in chosen)!=(bond.b in chosen)]
    return {'mode':mode,'seed_atom_ids':seeds,'atom_ids':ids,'bond_ids':bonds,'boundary_bonds':boundary,
            'chosen_shortest_paths':paths,'induced_query_graph':graph.subset(ids).payload(),
            'scope':'Literal declared connectivity only. A shortest connection is one stable ID-ordered path, not a unique chemical pathway.'}
