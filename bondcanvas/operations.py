"""Short public dispatch: all chemistry/geometry work stays in named modules."""
from collections import OrderedDict
from dataclasses import dataclass
import numpy as np
from .model import Graph
from .chemistry import valence_report,formula_for
from .topology import topology_report,distances_from,shortest_path
from .geometry import geometry_report
from .matching import find_matches,compare_graphs
from .source_inspection import source_report
from . import source_ink
from .labels import compare_printed_formula
from .values import InputError,mapping,sequence,record_id
from . import wedgeproof


@dataclass(frozen=True)
class Operation:
    title:str
    duty:str
    handler:object
    minimum:int=1
    maximum:int=1
    unit:str='graph'
    defaults:dict|None=None

    def public(self):
        return {'title':self.title,'duty':self.duty,'minimum':self.minimum,'maximum':self.maximum,
                'unit':self.unit,'defaults':self.defaults or {}}

    def capture_ids(self,raw):
        values=sequence(raw,'Original paper captures',self.minimum,self.maximum)
        ids=[record_id(v,'capture') for v in values]
        if len(set(ids))!=len(ids):
            raise InputError('Choose distinct original captures.')
        return ids


def planes(frame):
    main=(255-frame.rgb.astype(float).mean(axis=2))/255
    return {'main':main.astype(np.float32),'support':frame.valid.copy()}


def summary(frame,graph,params):
    return {'topology':topology_report(graph),'formula':formula_for(graph),'valence':valence_report(graph),
            'geometry':geometry_report(graph,params),'graph_fingerprint':graph.fingerprint(),
            'decision':{'usable':bool(graph.atoms),'reason':'Explicit manual paper graph; source and editable positions remain separate.'}}


def valence(frame,graph,params):
    report=valence_report(graph)
    report['decision']={'usable':bool(graph.atoms) and report['elementary_valence_valid'],
                        'reason':'Supported elementary valence only; ambiguity is reported instead of invented H counts.'}
    return report


def formula(frame,graph,params):
    report=formula_for(graph)
    if params.get('reference_formula'):
        report['printed_formula_comparison']=compare_printed_formula(report,params['reference_formula'])
    report['decision']={'usable':report['complete_under_supported_model'],
                        'reason':'A complete formula requires resolved supported atom and attached-H counts.'}
    return report


def connectivity(frame,graph,params):
    report=topology_report(graph)
    if graph.atoms and params.get('source_atom'):
        report['distances']=distances_from(graph,params['source_atom'])
    report['decision']={'usable':bool(graph.atoms),'reason':'Literal graph endpoints define connectivity; visual line crossings add no bonds.'}
    return report


def source(frame,graph,params):
    report=source_report(frame,graph,params)
    report['decision']={'usable':bool(graph.atoms),'reason':'Native image evidence is shown behind manual atom/bond assignments.'}
    return report


def drawing(frame,graph,params):
    report=geometry_report(graph,params)
    report['decision']={'usable':bool(graph.atoms),'reason':'Report actual label/bond geometry, not automatic chemical or stereo identity.'}
    return report


def literal_query(frame,graph,params):
    if params.get('query_graph') is not None:
        query=Graph.read(params['query_graph'])
    elif params.get('query_atom_ids'):
        query=graph.subset(params['query_atom_ids'],title=graph.title+' selected query')
    else:
        raise InputError('Choose query atom IDs or attach a literal query graph.')
    report=find_matches(query,graph,params.get('matching',{}))
    report['decision']={'usable':report['literal_match_exists'] is True,'reason':report.get('reason') or 'A complete literal graph mapping has native source-atom witnesses.'}
    return report


def literal_compare(frame,graph,params):
    other=Graph.read(params.get('other_graph'))
    report=compare_graphs(graph,other,params.get('matching',{}))
    report['decision']={'usable':report['same_literal_structure'] is True,
                        'reason':'Literal supported graph equality, with stereo identity explicitly outside scope.'}
    return report


def path_report(frame,graph,params):
    if not graph.atoms:
        raise InputError('Add atom marks before reading a connected graph path.')
    start=params.get('start_atom',graph.atoms[0].id)
    finish=params.get('finish_atom',graph.atoms[-1].id)
    report=shortest_path(graph,start,finish,params.get('excluded_bond_ids',[]))
    report['start_atom']=start
    report['finish_atom']=finish
    report['decision']={'usable':report['connected'],'reason':'Shortest literal bond path; missing original ink is not repaired by this graph calculation.'}
    return report


TOOLS=OrderedDict([
 ('overview',Operation('Whole manual structure review','Read original-linked graph, formula, valence and geometry together.',summary)),
 ('valence',Operation('Elementary valence and attached H','Check explicit and inferable hydrogens without inventing unresolved states.',valence)),
 ('formula',Operation('Formula, isotope and formal-charge ledger','Count actual graph atoms and supported attached hydrogens.',formula)),
 ('connectivity',Operation('Components, rings and bridge bonds','Inspect literal graph connectivity and a fundamental cycle basis.',connectivity)),
 ('source',Operation('Original atoms and bond-stroke evidence','Read native original anchors and manually nominated ink traces.',source)),
 ('geometry',Operation('Editable label and bond geometry','Read actual label collisions, unjoined crossings and clipped positions.',drawing)),
 ('query',Operation('Literal source-subgraph query','Match labelled atoms and bond orders and return original-source witnesses.',literal_query)),
 ('compare',Operation('Literal graph comparison','Compare exact supported labelled graphs, independent of atom IDs.',literal_compare)),
 ('path',Operation('Connected atom path','Read a literal path in a manually transcribed structure.',path_report)),
 ('ink',Operation('Observed original ink components','Inspect dark original pixel regions as manual tracing aids.',lambda f,g,p:source_ink.ink_components(f,p))),
 ('paper-quality',Operation('Original paper image range and support','Inspect original display counts and missing support.',lambda f,g,p:source_ink.paper_quality(f,p))),
 ('wedge-proof',Operation('Wedge bond proof · 楔键校样','Plan directed wedge marks for named stereocenters, check real-width full/half stroke separation, read back chirality and retain the master finding.',wedgeproof.wedge_operation)),
])


def known_operation(name):
    if name not in TOOLS:
        raise InputError('Choose an available paper structure operation.')
    return TOOLS[name]


def compute(store,workspace_id,operation,capture_ids,parameters):
    tool=known_operation(operation)
    ids=tool.capture_ids(capture_ids)
    handles=[store.find_capture(key,workspace_id) for key in ids]
    frame=store.load_frame(handles[0])
    params=dict(tool.defaults or {})
    params.update(mapping(parameters,'Structure operation settings'))
    graph=Graph.read(params.get('graph'),frame)
    output=tool.handler(frame,graph,params)
    report,arrays=output if isinstance(output,tuple) else (output,planes(frame))
    report['title']=tool.title
    report['unit']=tool.unit
    report['captures']=[{'id':h.id,'name':h.measurement.name,'capture_time':h.measurement.captured_at} for h in handles]
    report['graph_fingerprint']=graph.fingerprint()
    report['graph_title']=graph.title
    report['manual_transcription']=True
    report['stereochemistry_assigned']=False
    return handles,params,report,arrays


def reproduce(store,result):
    store.verify_result_sources(result)
    handles,params,report,arrays=compute(store,result.workspace_id,result.operation,result.captures,result.params)
    expected=store.load_result_arrays(result)
    same=set(expected)==set(arrays) and all(np.array_equal(expected[k],arrays[k],equal_nan=True) for k in arrays)
    return {'result_id':result.id,'same_report':report==result.report,'same_arrays':bool(same),
            'reproduced':bool(same and report==result.report),'fingerprint':result.fingerprint}
