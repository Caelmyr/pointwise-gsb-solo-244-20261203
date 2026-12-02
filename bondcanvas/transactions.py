"""Explicit manual table edits, validated together before a single revision commits."""
from copy import deepcopy
from .model import Graph,Atom,Bond,identity
from .values import InputError,mapping,sequence,boolean,integer
from .geometry import geometry_report
from .chemistry import valence_report,formula_for
from .differences import compare_revisions

ATOM_FIELDS={'element','charge','isotope','hydrogens','label','xy','source','source_box','role','note'}
BOND_FIELDS={'a','b','order','style','source_path','note'}


def unique_keys(rows,label):
    result=[]
    seen=set()
    for row in rows:
        row=mapping(row,label)
        key=identity(row.get('id'),label+' ID')
        if key in seen:
            raise InputError(label+' repeats an ID in one transaction.')
        seen.add(key)
        result.append((key,row))
    return result


def changed_record(previous,changes,allowed,label):
    if set(changes)-allowed-{'id'}:
        raise InputError(label+' contains an unsupported field.')
    output=deepcopy(previous)
    for field,value in changes.items():
        if field!='id':
            output[field]=value
    return output


def prepare_manual_transaction(graph,raw):
    request=mapping(raw,'Manual graph transaction')
    allowed={'atoms','bonds','delete_atoms','delete_bonds','cascade_deleted_atoms','title'}
    if set(request)-allowed:
        raise InputError('Manual transaction contains an unknown operation field.')
    atom_changes=unique_keys(sequence(request.get('atoms',[]),'Atom table edits',0,120),'Atom table edit')
    bond_changes=unique_keys(sequence(request.get('bonds',[]),'Bond table edits',0,180),'Bond table edit')
    delete_atoms=[identity(key,'Deleted atom') for key in sequence(request.get('delete_atoms',[]),'Deleted atoms',0,120)]
    delete_bonds=[identity(key,'Deleted bond') for key in sequence(request.get('delete_bonds',[]),'Deleted bonds',0,180)]
    if len(set(delete_atoms))!=len(delete_atoms) or len(set(delete_bonds))!=len(delete_bonds):
        raise InputError('Delete each atom or bond only once per transaction.')
    atoms={atom.id:atom.payload() for atom in graph.atoms}
    bonds={bond.id:bond.payload() for bond in graph.bonds}
    if set(delete_atoms)-atoms.keys() or set(delete_bonds)-bonds.keys():
        raise InputError('A deleted record does not belong to the current graph.')
    if set(delete_atoms)&{key for key,row in atom_changes}:
        raise InputError('Do not delete and edit the same atom in one transaction.')
    if set(delete_bonds)&{key for key,row in bond_changes}:
        raise InputError('Do not delete and edit the same bond in one transaction.')
    cascade=boolean(request.get('cascade_deleted_atoms',False),'Cascade atom deletion')
    for key in delete_bonds:
        del bonds[key]
    removed_by_cascade=[]
    for key,bond in list(bonds.items()):
        if bond['a'] in delete_atoms or bond['b'] in delete_atoms:
            if not cascade:
                raise InputError('Delete incident bonds explicitly, or enable cascade atom deletion.')
            removed_by_cascade.append(key)
            del bonds[key]
    for key in delete_atoms:
        del atoms[key]
    for key,changes in atom_changes:
        previous=atoms.get(key,{'id':key})
        atom=Atom.read(changed_record(previous,changes,ATOM_FIELDS,'Atom edit'),graph.shape)
        atoms[key]=atom.payload()
    for key,changes in bond_changes:
        if key in removed_by_cascade:
            raise InputError('A bond removed by cascade cannot also be edited.')
        previous=bonds.get(key,{'id':key})
        bond=Bond.read(changed_record(previous,changes,BOND_FIELDS,'Bond edit'),set(atoms),graph.shape)
        bonds[key]=bond.payload()
    payload=graph.payload()
    payload['atoms']=list(atoms.values())
    payload['bonds']=list(bonds.values())
    if 'title' in request:
        payload['title']=request['title']
    updated=Graph.read(payload)
    diff=compare_revisions(graph,updated)
    return updated,{'before_fingerprint':graph.fingerprint(),'after_fingerprint':updated.fingerprint(),
                    'changed':graph.fingerprint()!=updated.fingerprint(),'cascade_removed_bonds':removed_by_cascade,
                    'differences':diff,'formula':formula_for(updated),'valence':valence_report(updated),
                    'drawing':geometry_report(updated),
                    'note':'All explicit rows validate before a single commit. Chemical warnings are reported, not silently repaired.'}


def preview_transaction(store,key,raw):
    current=store.find_diagram(key)
    graph=store.load_graph(current)
    updated,report=prepare_manual_transaction(graph,raw)
    return {'diagram_id':key,'base_revision':current['revision'],'graph':updated.payload(),'review':report}


def commit_transaction(store,key,raw,expected):
    current=store.find_diagram(key)
    revision=integer(expected,'Expected graph revision',1,240)
    if revision!=current['revision']:
        from .store import StaleRecord
        raise StaleRecord('The graph changed. Preview the transaction against its current revision.')
    updated,report=prepare_manual_transaction(store.load_graph(current),raw)
    if not report['changed']:
        return {'diagram':current,'committed':False,'review':report}
    result=store.replace_diagram(key,updated.payload(),revision,'manual table transaction')
    return {'diagram':result,'committed':True,'review':report}
