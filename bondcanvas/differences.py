"""Direct revision-ID comparison, not inferred reaction atom mapping."""
from .model import Graph
from .chemistry import formula_for,compare_formula
from .matching import compare_graphs
from .values import InputError,mapping


ATOM_FIELDS=('element','charge','isotope','hydrogens','xy','source','label','source_box','role','note')
BOND_FIELDS=('a','b','order','style','source_path','note')


def changed_fields(first,second,names):
    out=[]
    for name in names:
        a=getattr(first,name)
        b=getattr(second,name)
        if a!=b:
            out.append({'field':name,'before':a,'after':b})
    return out


def compare_revisions(first,second):
    a=first.atom_map()
    b=second.atom_map()
    aa=first.bond_map()
    bb=second.bond_map()
    atom_changes=[]
    bond_changes=[]
    for identity in sorted(set(a)&set(b)):
        fields=changed_fields(a[identity],b[identity],ATOM_FIELDS)
        if fields:
            atom_changes.append({'atom_id':identity,'changes':fields})
    for identity in sorted(set(aa)&set(bb)):
        fields=changed_fields(aa[identity],bb[identity],BOND_FIELDS)
        if fields:
            bond_changes.append({'bond_id':identity,'changes':fields})
    geometry_fields={'xy','label'}
    source_fields={'source','source_box','role'}
    chemical_fields={'element','charge','isotope','hydrogens'}
    changed_atoms_chem=[row['atom_id'] for row in atom_changes if any(c['field'] in chemical_fields for c in row['changes'])]
    changed_atoms_source=[row['atom_id'] for row in atom_changes if any(c['field'] in source_fields for c in row['changes'])]
    only_geometry=not(set(a)^set(b) or set(aa)^set(bb) or bond_changes or changed_atoms_chem or changed_atoms_source)
    out={'before_fingerprint':first.fingerprint(),'after_fingerprint':second.fingerprint(),
         'same_original_bytes':first.original_sha256==second.original_sha256,
         'added_atom_ids':sorted(set(b)-set(a)),'removed_atom_ids':sorted(set(a)-set(b)),
         'added_bond_ids':sorted(set(bb)-set(aa)),'removed_bond_ids':sorted(set(aa)-set(bb)),
         'atom_changes':atom_changes,'bond_changes':bond_changes,
         'changed_chemical_atom_ids':changed_atoms_chem,'changed_source_anchor_atom_ids':changed_atoms_source,
         'only_drawing_geometry_or_labels_changed':bool(only_geometry),
         'formula_comparison':compare_formula(first,second),
         'scope':'Direct declared-ID revision differences. Atom IDs are not inferred physical reaction identities, and wedge/CIP identity is not assigned.'}
    return out


def source_anchor_inventory(graph):
    marked=[]
    drawn=[]
    unresolved=[]
    for atom in graph.atoms:
        row={'id':atom.id,'element':atom.element,'source':list(atom.source) if atom.source else None,
             'isotope':atom.isotope,'charge':atom.charge,'role':atom.role}
        if atom.role=='unresolved':
            unresolved.append(row)
        elif atom.source is None:
            drawn.append(row)
        else:
            marked.append(row)
    explicit_paths=[b.id for b in graph.bonds if b.source_path]
    return {'source_marked_atoms':marked,'new_user_drawn_atoms':drawn,'unresolved_atoms':unresolved,
            'explicit_original_bond_path_ids':explicit_paths,'original_sha256':graph.original_sha256,
            'warning':'An assigned element is manual information. An original anchor does not itself prove that the image glyph was recognized correctly.'}


def graph_caption(graph):
    formula=formula_for(graph)
    return {'title':graph.title,'literal_formula':formula['formula'],
            'formula_complete':formula['complete_under_supported_model'],
            'atoms':len(graph.atoms),'bonds':len(graph.bonds),'synthetic':graph.synthetic,
            'graph_fingerprint':graph.fingerprint(),'source_sha256':graph.original_sha256,
            'source_marked_atoms':sum(a.source is not None for a in graph.atoms),
            'unresolved_elements':sum(a.element=='?' for a in graph.atoms),
            'stereochemistry_assigned':False}
