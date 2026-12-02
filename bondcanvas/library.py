"""Small workspace index over explicit graph fields, with honest query limits."""
from collections import Counter
from .chemistry import formula_for
from .topology import topology_report
from .matching import find_matches
from .values import InputError,mapping,integer,text_value,member


def diagram_summary(store,diagram):
    graph=store.load_graph(diagram)
    formula=formula_for(graph)
    topology=topology_report(graph)
    counts=Counter(a.element for a in graph.atoms)
    return {'id':diagram['id'],'capture_id':diagram['capture_id'],'title':diagram['title'],'revision':diagram['revision'],
            'graph_fingerprint':diagram['fingerprint'],'original_sha256':graph.original_sha256,
            'formula':formula['formula'],'formula_complete':formula['complete_under_supported_model'],
            'formal_charge':formula['total_formal_charge'],'element_counts':dict(sorted(counts.items())),
            'explicit_isotope_atoms':sum(a.isotope is not None for a in graph.atoms),
            'atom_count':len(graph.atoms),'bond_count':len(graph.bonds),'component_count':topology['component_count'],
            'cycle_rank':topology['cycle_rank'],'source_anchor_count':sum(a.source is not None for a in graph.atoms),
            'unresolved_atom_count':sum(a.element=='?' or a.role=='unresolved' for a in graph.atoms),
            'synthetic':graph.synthetic,'updated_at':diagram['updated_at']}


def list_structures(store,workspace_id,raw=None):
    params=mapping(raw or {},'Structure library filters')
    store.find_workspace(workspace_id)
    words=text_value(params.get('query',''),'Structure text filter',100,required=False).lower().split()
    element=params.get('element','')
    formula=params.get('formula','')
    minimum=integer(params.get('minimum_atoms',0),'Minimum atom count',0,120)
    maximum=integer(params.get('maximum_atoms',120),'Maximum atom count',minimum,120)
    required_charge=params.get('charge')
    if required_charge is not None and required_charge!='':
        required_charge=integer(required_charge,'Required total formal charge',-100,100)
    else:
        required_charge=None
    rows=[]
    for diagram in store.list_diagrams(workspace_id):
        row=diagram_summary(store,diagram)
        searchable=(row['title']+' '+(row['formula'] or '')).lower()
        if any(word not in searchable for word in words):
            continue
        if element and row['element_counts'].get(element,0)==0:
            continue
        if formula and row['formula']!=formula:
            continue
        if not minimum<=row['atom_count']<=maximum:
            continue
        if required_charge is not None and row['formal_charge']!=required_charge:
            continue
        rows.append(row)
    sort=member(params.get('sort','updated'),('updated','title','atoms','formula'),'Structure library ordering')
    if sort=='updated':
        rows.sort(key=lambda r:(r['updated_at'],r['id']),reverse=True)
    elif sort=='title':
        rows.sort(key=lambda r:(r['title'].casefold(),r['id']))
    elif sort=='atoms':
        rows.sort(key=lambda r:(r['atom_count'],r['title']))
    else:
        rows.sort(key=lambda r:(r['formula'] is None,r['formula'] or '',r['title']))
    return {'workspace_id':workspace_id,'structures':rows,'count':len(rows),
            'scope':'Explicit editable graphs and literal composition, not automatic chemical identity or interpretation of unmarked source ink.'}


def search_literal_library(store,workspace_id,query,raw=None):
    params=mapping(raw or {},'Library literal query settings')
    store.find_workspace(workspace_id)
    maximum=integer(params.get('maximum_structures',40),'Maximum structures to query',1,40)
    rows=[]
    incomplete=[]
    documents=store.list_diagrams(workspace_id)
    for document in documents[:maximum]:
        graph=store.load_graph(document)
        result=find_matches(query,graph,params.get('matching',{}))
        rows.append({'diagram_id':document['id'],'title':document['title'],'capture_id':document['capture_id'],
                     'literal_match_exists':result['literal_match_exists'],'displayed_matches':result['match_count_displayed'],
                     'search_complete':result['search_complete'],'match_witnesses':result['matches']})
        if not result['search_complete']:
            incomplete.append(document['id'])
    skipped=[d['id'] for d in documents[maximum:]]
    return {'query_title':query.title,'query_fingerprint':query.fingerprint(),'results':rows,
            'queried_structures':len(rows),'unqueried_diagram_ids':skipped,'incomplete_diagram_ids':incomplete,
            'all_queries_complete':not skipped and not incomplete,
            'scope':'Each explicit known graph is queried separately. No unknown candidate graph, reaction or multi-image identity is inferred.'}


def workspace_summary(store,workspace_id):
    rows=list_structures(store,workspace_id)['structures']
    sources=store.list_captures(workspace_id)
    formulas=Counter(row['formula'] for row in rows if row['formula'])
    unresolved=[row['id'] for row in rows if row['unresolved_atom_count'] or not row['formula_complete']]
    return {'workspace_id':workspace_id,'original_capture_count':len(sources),'editable_graph_count':len(rows),
            'current_atom_count':sum(row['atom_count'] for row in rows),'current_bond_count':sum(row['bond_count'] for row in rows),
            'complete_formula_counts':[{'formula':key,'drawings':value} for key,value in sorted(formulas.items())],
            'unresolved_diagram_ids':unresolved,'saved_findings':len(store.list_results(workspace_id)),
            'note':'A repeated formula is not a duplicate molecular structure or stereo identity.'}
