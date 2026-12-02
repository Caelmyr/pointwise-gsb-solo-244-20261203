"""Conservative elementary organic valence and formula accounting, not CIP."""
from collections import Counter
from .values import InputError

VALENCES={
 ('H',0):(1,),('H',1):(0,),('H',-1):(0,),
 ('B',0):(3,),('B',-1):(4,),('C',0):(4,),('C',1):(3,),('C',-1):(3,),
 ('N',0):(3,),('N',1):(4,),('N',-1):(2,),('O',0):(2,),('O',1):(3,),('O',-1):(1,),
 ('F',0):(1,),('F',-1):(0,),('Cl',0):(1,),('Cl',-1):(0,),
 ('Br',0):(1,),('Br',-1):(0,),('I',0):(1,),('I',-1):(0,),
 ('Si',0):(4,),('P',0):(3,5),('S',0):(2,4,6)
}


def atom_valence(atom,adjacency):
    bonds=adjacency[atom.id]
    observed=sum(b.order for b in bonds.values())
    allowed=VALENCES.get((atom.element,atom.charge),())
    row={'atom_id':atom.id,'element':atom.element,'formal_charge':atom.charge,
         'bond_order_sum':observed,'bond_count':len(bonds),'allowed_valences':list(allowed),
         'explicit_attached_hydrogens':atom.hydrogens,'hydrogen_candidates':[],
         'resolved_hydrogens':None,'status':'unresolved','reason':None}
    if atom.element=='?':
        row['reason']='The source element is unresolved.'
        return row
    if not allowed:
        row['status']='unsupported'
        row['reason']='This charge/element combination is outside the elementary valence model.'
        if atom.hydrogens is not None:
            row['resolved_hydrogens']=atom.hydrogens
        return row
    if atom.hydrogens is not None:
        total=observed+atom.hydrogens
        if total in allowed:
            row['hydrogen_candidates']=[atom.hydrogens]
            row['resolved_hydrogens']=atom.hydrogens
            row['status']='valid'
            row['reason']='Explicit attached hydrogen count agrees with the supported valence.'
        else:
            row['status']='invalid'
            row['reason']='Explicit hydrogen count and bond orders do not fit a supported valence.'
        return row
    candidates=sorted({valence-observed for valence in allowed if valence>=observed})
    if atom.element=='H':
        candidates=[0] if observed in allowed else []
    row['hydrogen_candidates']=candidates
    if not candidates:
        row['status']='invalid'
        row['reason']='Bond orders already exceed every supported valence.'
    elif len(candidates)==1:
        row['status']='valid'
        row['resolved_hydrogens']=candidates[0]
        row['reason']='One supported implicit hydrogen count remains.'
    else:
        row['status']='ambiguous'
        row['reason']='Several valence/H states remain; enter the observed hydrogen count instead of guessing.'
    return row


def valence_report(graph):
    adjacency=graph.adjacency()
    rows=[atom_valence(a,adjacency) for a in graph.atoms]
    statuses=Counter(row['status'] for row in rows)
    explicit_bond_styles=[{'bond_id':b.id,'style':b.style,'narrow_atom':b.a if b.style in ('wedge','hashed') else None}
                          for b in graph.bonds if b.style!='plain']
    return {'atoms':rows,'status_counts':dict(statuses),'elementary_valence_valid':all(row['status']=='valid' for row in rows),
            'unresolved_atom_ids':[r['atom_id'] for r in rows if r['resolved_hydrogens'] is None],
            'bond_styles':explicit_bond_styles,
            'scope':'Elementary main-group formal valence/H accounting. Wedge/hash styles are preserved drawing evidence, not an assigned R/S or E/Z result.',
            'limitations':['No aromaticity perception or tautomer normalization.','No radicals, coordinate/dative bonds, transition-metal valence or CIP assignment.','P/S with several supported H counts remains ambiguous unless H is supplied.']}


def hill_order(elements):
    items=set(elements)
    if 'C' in items:
        return [key for key in ('C','H') if key in items]+sorted(items-{'C','H'})
    return sorted(items)


def format_formula(counts,isotopes=None,charge=0):
    isotopes=isotopes or {}
    elements=set(counts)|{key[0] for key in isotopes}
    out=[]
    for element in hill_order(elements):
        ordinary=counts.get(element,0)
        if ordinary:
            out.append(element+(str(ordinary) if ordinary!=1 else ''))
        labelled=sorted((mass,n) for (symbol,mass),n in isotopes.items() if symbol==element and n)
        for mass,n in labelled:
            out.append(f'[{mass}{element}]'+(str(n) if n!=1 else ''))
    if charge:
        out.append('^'+(str(abs(charge)) if abs(charge)!=1 else '')+('+' if charge>0 else '-'))
    return ''.join(out)


def formula_for(graph,atom_ids=None):
    chosen=set(atom_ids) if atom_ids is not None else {a.id for a in graph.atoms}
    adjacency=graph.adjacency()
    counts=Counter()
    isotopes=Counter()
    unknown=[]
    invalid=[]
    charge=0
    rows=[]
    for atom in graph.atoms:
        if atom.id not in chosen:
            continue
        state=atom_valence(atom,adjacency)
        rows.append(state)
        charge+=atom.charge
        if atom.element=='?':
            unknown.append(atom.id)
            continue
        if atom.isotope is None:
            counts[atom.element]+=1
        else:
            isotopes[(atom.element,atom.isotope)]+=1
        hydrogen=state['resolved_hydrogens']
        if hydrogen is None:
            unknown.append(atom.id)
        else:
            counts['H']+=hydrogen
        if state['status'] in ('invalid','unsupported'):
            invalid.append(atom.id)
    complete=bool(chosen) and not unknown and not invalid
    ordinary={element:int(counts[element]) for element in hill_order(counts) if counts[element]}
    labelled=[{'element':element,'mass_number':mass,'count':int(n)} for (element,mass),n in sorted(isotopes.items())]
    return {'formula':format_formula(counts,isotopes,charge) if complete else None,
            'known_element_counts':ordinary,'explicit_isotopes':labelled,'total_formal_charge':charge,
            'complete_under_supported_model':complete,'unknown_atom_ids':unknown,'invalid_or_unsupported_atom_ids':invalid,
            'atom_hydrogen_states':rows,'note':'Attached hydrogens belong to the full graph; selecting a fragment does not silently cap its cut bonds.'}


def atom_display(atom,state=None,*,carbon_labels=False):
    if atom.label:
        return atom.label
    if atom.element=='C' and atom.isotope is None and atom.charge==0 and not carbon_labels:
        return ''
    prefix=str(atom.isotope) if atom.isotope is not None else ''
    text=prefix+atom.element
    hydrogen=atom.hydrogens if atom.hydrogens is not None else state.get('resolved_hydrogens') if state else None
    if hydrogen and atom.element!='H':
        text+='H'+(str(hydrogen) if hydrogen!=1 else '')
    if atom.charge:
        text+=(str(abs(atom.charge)) if abs(atom.charge)!=1 else '')+('+' if atom.charge>0 else '-')
    return text


def literal_atom_token(atom):
    return {'element':atom.element,'charge':atom.charge,'isotope':atom.isotope,'attached_hydrogens':atom.hydrogens,
            'unresolved':atom.role=='unresolved' or atom.element=='?'}


def compare_formula(first,second):
    a=formula_for(first)
    b=formula_for(second)
    elements=set(a['known_element_counts'])|set(b['known_element_counts'])
    changes=[]
    for element in hill_order(elements):
        delta=b['known_element_counts'].get(element,0)-a['known_element_counts'].get(element,0)
        if delta:
            changes.append({'element':element,'second_minus_first':delta})
    same=a['complete_under_supported_model'] and b['complete_under_supported_model'] and a['formula']==b['formula']
    return {'first':a,'second':b,'known_element_changes':changes,'same_complete_formula':bool(same),
            'warning':'Equal formula does not establish equal molecular connectivity or stereochemistry.'}
