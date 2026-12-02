"""Bounded literal labelled-graph matching with source-atom witnesses."""
from collections import Counter
from time import monotonic
from .chemistry import atom_valence,compare_formula
from .model import Graph
from .values import InputError,mapping,integer,boolean,member,sequence


class SearchLimit(Exception):
    pass


def parameters(raw):
    p=mapping(raw,'Literal graph query settings')
    return {
        'mode':member(p.get('mode','subgraph'),('subgraph','exact'),'Graph match mode'),
        'maximum_matches':integer(p.get('maximum_matches',100),'Maximum displayed graph matches',1,500),
        'maximum_states':integer(p.get('maximum_states',100000),'Graph search state ceiling',100,300000),
        'induced':boolean(p.get('induced',False),'Induced subgraph matching'),
        'match_drawing_styles':boolean(p.get('match_drawing_styles',False),'Literal bond style matching'),
        'respect_isotopes':boolean(p.get('respect_isotopes',True),'Respect explicit isotope labels'),
        'respect_charge':boolean(p.get('respect_charge',True),'Respect formal charge'),
        'respect_explicit_h':boolean(p.get('respect_explicit_h',True),'Respect explicit attached hydrogens'),
        'unique_atom_sets':boolean(p.get('unique_atom_sets',True),'Merge automorphic hits on the same target atom set'),
    }


def atom_matches(query,target,qadj,tadj,p):
    if query.element!=target.element:
        return False
    if query.element=='?' or query.role=='unresolved' or target.role=='unresolved':
        return False
    if p['respect_charge'] and query.charge!=target.charge:
        return False
    if p['respect_isotopes'] and query.isotope!=target.isotope:
        return False
    if p['respect_explicit_h'] and query.hydrogens is not None:
        target_h=atom_valence(target,tadj)['resolved_hydrogens']
        if target_h!=query.hydrogens:
            return False
    if p['mode']=='exact' and len(qadj[query.id])!=len(tadj[target.id]):
        return False
    if p['mode']=='subgraph' and len(qadj[query.id])>len(tadj[target.id]):
        return False
    qorders=Counter(b.order for b in qadj[query.id].values())
    torders=Counter(b.order for b in tadj[target.id].values())
    if any(n>torders.get(order,0) for order,n in qorders.items()):
        return False
    return True


def bond_matches(query,target,qstart,tstart,p):
    if query.order!=target.order:
        return False
    if not p['match_drawing_styles']:
        return True
    if query.style!=target.style:
        return False
    if query.style in ('wedge','hashed'):
        return (query.a==qstart)==(target.a==tstart)
    return True


def fingerprint_counts(graph,p):
    counts=Counter()
    for atom in graph.atoms:
        signature=[atom.element]
        if p['respect_charge']:
            signature.append(atom.charge)
        if p['respect_isotopes']:
            signature.append(atom.isotope)
        counts[tuple(signature)]+=1
    return counts


def find_matches(query,target,raw=None):
    p=parameters(raw or {})
    if not query.atoms:
        raise InputError('A literal structure query needs at least one atom.')
    if len(query.atoms)>len(target.atoms):
        return empty_result(query,target,p,'The query has more atoms than the target.')
    if p['mode']=='exact' and (len(query.atoms)!=len(target.atoms) or len(query.bonds)!=len(target.bonds)):
        return empty_result(query,target,p,'Exact graphs have different atom or bond counts.')
    qcounts=fingerprint_counts(query,p)
    tcounts=fingerprint_counts(target,p)
    if any(n>tcounts.get(key,0) for key,n in qcounts.items()):
        return empty_result(query,target,p,'Literal element/charge/isotope counts cannot match.')
    qatoms=query.atom_map()
    tatoms=target.atom_map()
    qadj=query.adjacency()
    tadj=target.adjacency()
    candidates={}
    for qa in query.atoms:
        available=[ta.id for ta in target.atoms if atom_matches(qa,ta,qadj,tadj,p)]
        if not available:
            return empty_result(query,target,p,f'No eligible literal target for query atom {qa.id}.')
        candidates[qa.id]=sorted(available)
    mapping_now={}
    used=set()
    matches=[]
    atom_sets=set()
    states=0
    truncated=False
    def compatible(qid,tid):
        for previous,mapped in mapping_now.items():
            qb=qadj[qid].get(previous)
            tb=tadj[tid].get(mapped)
            if qb is not None:
                if tb is None or not bond_matches(qb,tb,qid,tid,p):
                    return False
            elif (p['induced'] or p['mode']=='exact') and tb is not None:
                return False
        return True
    def choose_next():
        remaining=[key for key in qatoms if key not in mapping_now]
        return min(remaining,key=lambda key:(-sum(n in mapping_now for n in qadj[key]),len(candidates[key]),-len(qadj[key]),key))
    def forward_possible(qid,tid):
        for neighbor,qbond in qadj[qid].items():
            if neighbor in mapping_now:
                continue
            possible=False
            for candidate in candidates[neighbor]:
                if candidate in used or candidate==tid:
                    continue
                tbond=tadj[tid].get(candidate)
                if tbond is not None and bond_matches(qbond,tbond,qid,tid,p):
                    possible=True
                    break
            if not possible:
                return False
        return True
    def descend():
        nonlocal states,truncated
        states+=1
        if states>p['maximum_states']:
            truncated=True
            raise SearchLimit()
        if len(mapping_now)==len(qatoms):
            target_set=tuple(sorted(mapping_now.values()))
            if p['unique_atom_sets'] and target_set in atom_sets:
                return
            atom_sets.add(target_set)
            matches.append(dict(mapping_now))
            if len(matches)>=p['maximum_matches']:
                truncated=True
                raise SearchLimit()
            return
        qid=choose_next()
        for tid in candidates[qid]:
            if tid in used or not compatible(qid,tid) or not forward_possible(qid,tid):
                continue
            mapping_now[qid]=tid
            used.add(tid)
            descend()
            used.remove(tid)
            del mapping_now[qid]
    try:
        descend()
    except SearchLimit:
        pass
    rows=[]
    for i,found in enumerate(matches,1):
        bonds=[]
        for qb in query.bonds:
            tb=tadj[found[qb.a]][found[qb.b]]
            bonds.append({'query_bond':qb.id,'target_bond':tb.id})
        atoms=[]
        for qid,tid in sorted(found.items()):
            a=tatoms[tid]
            atoms.append({'query_atom':qid,'target_atom':tid,'target_element':a.element,
                          'original_anchor':list(a.source) if a.source else None,'role':a.role})
        rows.append({'index':i,'atom_map':dict(sorted(found.items())),'atoms':atoms,'bonds':bonds})
    return {'query_title':query.title,'target_title':target.title,'mode':p['mode'],'settings':p,
            'match_count_displayed':len(rows),'matches':rows,'searched_states':states,
            'search_complete':not truncated,'limit_reached':truncated,
            'negative_result_certified':not rows and not truncated,
            'literal_match_exists':True if rows else False if not truncated else None,
            'scope':'Literal atom/charge/isotope/bond-order graph matching only. No CIP, stereochemical identity, aromatic equivalence, resonance, tautomer or Markush inference.',
            'reason':None if rows else 'No complete literal mapping found.' if not truncated else 'Search limit reached before a complete answer.'}


def empty_result(query,target,p,reason):
    return {'query_title':query.title,'target_title':target.title,'mode':p['mode'],'settings':p,
            'match_count_displayed':0,'matches':[],'searched_states':0,'search_complete':True,
            'limit_reached':False,'negative_result_certified':True,'literal_match_exists':False,
            'scope':'Literal supported labelled-graph matching, not stereochemical or normalized chemical identity.',
            'reason':reason}


def selected_query(graph,ids):
    chosen=sequence(ids,'Query source atoms',1,len(graph.atoms))
    if len(set(chosen))!=len(chosen):
        raise InputError('Choose every query atom once.')
    return graph.subset(chosen,title=graph.title+' literal query')


def compare_graphs(first,second,raw=None):
    p=dict(raw or {},mode='exact')
    result=find_matches(first,second,p)
    result['formula_comparison']=compare_formula(first,second)
    result['same_literal_structure']=result['literal_match_exists']
    result['identity_warning']='A literal graph match does not establish stereochemical identity; wedge glyphs remain unassigned original drawing evidence.'
    return result
