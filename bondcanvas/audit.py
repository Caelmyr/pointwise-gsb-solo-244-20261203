"""Consistency checks between typed labels, explicit fields and source anchors."""
from .labels import parse_atom_label
from .chemistry import atom_valence
from .geometry import label_boxes,point_segment_distance
from .values import InputError,value_range


def label_consistency(graph):
    adjacency=graph.adjacency()
    rows=[]
    for atom in graph.atoms:
        if not atom.label:
            rows.append({'atom_id':atom.id,'state':'automatic display','differences':[]})
            continue
        try:
            parsed=parse_atom_label(atom.label)
        except InputError:
            rows.append({'atom_id':atom.id,'state':'unparsed literal display label','label':atom.label,
                         'differences':[],'note':'A non-atomic abbreviation is kept as text; it does not expand this graph.'})
            continue
        state=atom_valence(atom,adjacency)
        fields={'element':atom.element,'charge':atom.charge,'isotope':atom.isotope}
        if parsed['hydrogens'] is not None:
            fields['hydrogens']=state['resolved_hydrogens']
        differences=[]
        for key,value in fields.items():
            if value!=parsed[key]:
                differences.append({'field':key,'graph_value':value,'typed_label_value':parsed[key]})
        rows.append({'atom_id':atom.id,'state':'conflicting typed label' if differences else 'consistent atomic label',
                     'label':atom.label,'differences':differences})
    return {'atoms':rows,'conflicting_atom_ids':[r['atom_id'] for r in rows if r['state']=='conflicting typed label'],
            'scope':'Typed-label versus explicit-field consistency only. The image glyph itself is not recognized or verified.'}


def source_trace_endpoints(graph,params=None):
    params=params or {}
    maximum=value_range(params.get('trace_endpoint_tolerance_px',25),'Manual trace endpoint tolerance',1,100)
    atoms=graph.atom_map()
    rows=[]
    for bond in graph.bonds:
        if not bond.source_path:
            continue
        a=atoms[bond.a]
        b=atoms[bond.b]
        if a.source is None or b.source is None:
            rows.append({'bond_id':bond.id,'state':'manual trace without both atom anchors'})
            continue
        import numpy as np
        first,last=bond.source_path[0],bond.source_path[-1]
        direct=float(np.linalg.norm(np.asarray(first)-a.source)+np.linalg.norm(np.asarray(last)-b.source))
        reverse=float(np.linalg.norm(np.asarray(first)-b.source)+np.linalg.norm(np.asarray(last)-a.source))
        close_a=float(np.linalg.norm(np.asarray(first)-a.source))<=maximum
        close_b=float(np.linalg.norm(np.asarray(last)-b.source))<=maximum
        rows.append({'bond_id':bond.id,'state':'near declared endpoints' if close_a and close_b else 'check original trace endpoints',
                     'direct_endpoint_distance_sum_px':direct,'reverse_endpoint_distance_sum_px':reverse,
                     'reversed_trace_is_closer':reverse+1e-6<direct,
                     'drawing_style':bond.style,'narrow_atom_if_styled':bond.a if bond.style in ('wedge','hashed') else None})
    return {'bond_traces':rows,'endpoint_tolerance_px':maximum,
            'scope':'Geometric relation of manually assigned original paths. A warning neither creates nor removes a chemical bond.'}


def document_audit(frame,graph,params=None):
    from .inventory import graph_inventory
    from .geometry import geometry_report
    from .chemistry import valence_report,formula_for
    labels=label_consistency(graph)
    source=graph_inventory(frame,graph)
    geometry=geometry_report(graph,params)
    valence=valence_report(graph)
    issues=[]
    if not source['source_bound']:
        issues.append('original byte or coordinate binding failed')
    if source['unobserved_anchor_atoms']:
        issues.append('some manual atoms point into unobserved original pixels')
    if labels['conflicting_atom_ids']:
        issues.append('typed display labels disagree with explicit graph fields')
    if not valence['elementary_valence_valid']:
        issues.append('some elementary valence/H states remain invalid or unresolved')
    if geometry['overlapping_labels']:
        issues.append('editable labels overlap')
    if geometry['unjoined_bond_crossings']:
        issues.append('unjoined drawing bonds cross')
    return {'source_inventory':source,'typed_labels':labels,'valence':valence,'formula':formula_for(graph),
            'geometry':geometry,'original_trace_endpoints':source_trace_endpoints(graph,params),
            'issues':issues,'scope':'Normal graph-editor consistency, not a chemical or source-observation certificate.',
            'decision':{'usable':bool(graph.atoms) and not issues,'reason':'Review original evidence, explicit graph fields and actual drawing warnings together.'}}
