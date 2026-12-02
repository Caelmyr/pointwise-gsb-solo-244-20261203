"""Explicit graph connectivity and fundamental rings; no aromaticity guess."""
from collections import deque,Counter
from .values import InputError,sequence,integer


def components(graph):
    adjacency=graph.adjacency()
    unseen=set(adjacency)
    output=[]
    while unseen:
        start=min(unseen)
        queue=[start]
        found=[]
        unseen.remove(start)
        while queue:
            item=queue.pop()
            found.append(item)
            for neighbor in sorted(adjacency[item]):
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    queue.append(neighbor)
        output.append(sorted(found))
    return output


def shortest_path(graph,start,finish,excluded_bonds=()):
    adjacency=graph.adjacency()
    if start not in adjacency or finish not in adjacency:
        raise InputError('Choose existing atom IDs for a graph path.')
    excluded=set(excluded_bonds)
    queue=deque([start])
    previous={start:None}
    previous_bond={}
    while queue:
        atom=queue.popleft()
        if atom==finish:
            break
        for neighbor,bond in sorted(adjacency[atom].items()):
            if bond.id in excluded or neighbor in previous:
                continue
            previous[neighbor]=atom
            previous_bond[neighbor]=bond.id
            queue.append(neighbor)
    if finish not in previous:
        return {'connected':False,'atoms':[],'bonds':[],'bond_count':None}
    atoms=[]
    bonds=[]
    at=finish
    while at is not None:
        atoms.append(at)
        if at in previous_bond:
            bonds.append(previous_bond[at])
        at=previous[at]
    atoms.reverse()
    bonds.reverse()
    return {'connected':True,'atoms':atoms,'bonds':bonds,'bond_count':len(bonds)}


def spanning_forest(graph):
    adjacency=graph.adjacency()
    visited=set()
    tree=[]
    parent={}
    depth={}
    roots=[]
    for start in sorted(adjacency):
        if start in visited:
            continue
        roots.append(start)
        visited.add(start)
        parent[start]=None
        depth[start]=0
        queue=deque([start])
        while queue:
            atom=queue.popleft()
            for neighbor,bond in sorted(adjacency[atom].items()):
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                parent[neighbor]=atom
                depth[neighbor]=depth[atom]+1
                tree.append(bond.id)
                queue.append(neighbor)
    return {'tree_bonds':tree,'parent':parent,'depth':depth,'roots':roots}


def fundamental_cycles(graph):
    forest=spanning_forest(graph)
    tree=set(forest['tree_bonds'])
    out=[]
    for bond in sorted(graph.bonds,key=lambda b:b.id):
        if bond.id in tree:
            continue
        # A unique path in the chosen spanning tree closes each non-tree edge.
        excluded=[b.id for b in graph.bonds if b.id not in tree]
        path=shortest_path(graph,bond.a,bond.b,excluded)
        if not path['connected']:
            raise RuntimeError('A non-tree graph edge has no spanning-tree path.')
        out.append({'closing_bond':bond.id,'atoms':path['atoms'],'bonds':[*path['bonds'],bond.id],
                    'size':len(path['atoms'])})
    rank=len(graph.bonds)-len(graph.atoms)+len(forest['roots'])
    if len(out)!=rank:
        raise RuntimeError('Fundamental cycle count differs from graph cycle rank.')
    return out,rank


def bridges_and_cut_atoms(graph):
    adjacency=graph.adjacency()
    discovery={}
    low={}
    parent={}
    bridges=[]
    cut=set()
    clock=0
    def visit(atom):
        nonlocal clock
        discovery[atom]=clock
        low[atom]=clock
        clock+=1
        children=0
        for neighbor,bond in sorted(adjacency[atom].items()):
            if neighbor not in discovery:
                parent[neighbor]=atom
                children+=1
                visit(neighbor)
                low[atom]=min(low[atom],low[neighbor])
                if low[neighbor]>discovery[atom]:
                    bridges.append(bond.id)
                if atom in parent and low[neighbor]>=discovery[atom]:
                    cut.add(atom)
            elif parent.get(atom)!=neighbor:
                low[atom]=min(low[atom],discovery[neighbor])
        if atom not in parent and children>1:
            cut.add(atom)
    for atom in sorted(adjacency):
        if atom not in discovery:
            visit(atom)
    return sorted(bridges),sorted(cut)


def ring_systems(graph):
    bridges,cut=bridges_and_cut_atoms(graph)
    outside=set(bridges)
    adjacency=graph.adjacency()
    ring_atoms={a.id for a in graph.atoms if any(b.id not in outside for b in adjacency[a.id].values())}
    unseen=set(ring_atoms)
    groups=[]
    while unseen:
        start=min(unseen)
        queue=[start]
        unseen.remove(start)
        group=[]
        bond_ids=set()
        while queue:
            atom=queue.pop()
            group.append(atom)
            for neighbor,bond in adjacency[atom].items():
                if bond.id in outside:
                    continue
                bond_ids.add(bond.id)
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    queue.append(neighbor)
        groups.append({'atoms':sorted(group),'bonds':sorted(bond_ids),
                       'cycle_rank':len(bond_ids)-len(group)+1})
    return groups


def adjacency_table(graph):
    adjacency=graph.adjacency()
    rows=[]
    for atom in graph.atoms:
        neighbors=[]
        for neighbor,bond in sorted(adjacency[atom.id].items()):
            neighbors.append({'atom_id':neighbor,'bond_id':bond.id,'order':bond.order,'style':bond.style})
        rows.append({'atom_id':atom.id,'degree':len(neighbors),'neighbors':neighbors})
    return rows


def topology_report(graph):
    groups=components(graph)
    cycles,rank=fundamental_cycles(graph)
    bridges,cut=bridges_and_cut_atoms(graph)
    degrees=Counter(len(v) for v in graph.adjacency().values())
    return {'atom_count':len(graph.atoms),'bond_count':len(graph.bonds),'component_count':len(groups),
            'components':groups,'cycle_rank':rank,'fundamental_cycles':cycles,'ring_systems':ring_systems(graph),
            'bridge_bond_ids':bridges,'articulation_atom_ids':cut,'degree_histogram':{str(k):v for k,v in sorted(degrees.items())},
            'adjacency':adjacency_table(graph),'scope':'Literal graph cycles and connectivity, not chemically perceived aromatic rings or a unique smallest-ring set.'}


def distances_from(graph,source):
    adjacency=graph.adjacency()
    if source not in adjacency:
        raise InputError('Choose an existing source atom.')
    queue=deque([source])
    distances={source:0}
    while queue:
        atom=queue.popleft()
        for neighbor in adjacency[atom]:
            if neighbor not in distances:
                distances[neighbor]=distances[atom]+1
                queue.append(neighbor)
    return [{'atom_id':a.id,'bond_distance':distances.get(a.id)} for a in graph.atoms]
