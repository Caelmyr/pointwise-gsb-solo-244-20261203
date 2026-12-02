"""A declared, conservative V2000 connection-table subset for ordinary drawings."""
from dataclasses import replace
import math
from .graphio import read_bytes
from .model import Graph,ELEMENTS
from .values import InputError,integer,value_range,text_value

CHARGE_CODES={0:0,1:3,2:2,3:1,5:-1,6:-2,7:-3}
STYLE_CODES={'plain':0,'wedge':1,'hashed':6,'wavy':4}
CODE_STYLES={value:key for key,value in STYLE_CODES.items()}
MAX_MOL=256*1024


def int_field(line,start,end,label):
    token=line[start:end].strip()
    try:
        return int(token) if token else 0
    except ValueError as error:
        raise InputError(f'The V2000 {label} field is not an integer.') from error


def float_field(line,start,end,label):
    token=line[start:end].strip()
    try:
        result=float(token) if token else 0
    except ValueError as error:
        raise InputError(f'The V2000 {label} field is not numeric.') from error
    if not math.isfinite(result):
        raise InputError('MOL drawing coordinates must be finite.')
    return result


def property_rows(kind,entries):
    lines=[]
    for i in range(0,len(entries),8):
        group=entries[i:i+8]
        lines.append('M  '+kind+f'{len(group):3d}'+''.join(f'{a:4d}{v:4d}' for a,v in group))
    return lines


def encode_mol(graph):
    if any(a.element=='?' for a in graph.atoms):
        raise InputError('The basic MOL transport requires explicit supported elements; use native graph JSON for unresolved marks.')
    if any(a.hydrogens is not None and a.hydrogens>4 for a in graph.atoms):
        raise InputError('This V2000 subset carries attached H0–H4; use native graph JSON for other annotations.')
    title=graph.title.replace('\n',' ').replace('\r',' ')[:80]
    lines=[title,'  BondCanvas       2D','Connectivity drawing; no source pixels or assigned CIP labels.',
           f'{len(graph.atoms):3d}{len(graph.bonds):3d}  0  0  0  0            999 V2000']
    index={a.id:i+1 for i,a in enumerate(graph.atoms)}
    for atom in graph.atoms:
        x=atom.xy[0]/40
        y=-atom.xy[1]/40
        if abs(x)>=9999 or abs(y)>=9999:
            raise InputError('A drawing coordinate exceeds the fixed-width V2000 field.')
        hcode=0 if atom.hydrogens is None else atom.hydrogens+1
        lines.append(f'{x:10.4f}{y:10.4f}{0:10.4f} {atom.element:<3}{0:2d}{0:3d}{0:3d}{hcode:3d}'+''.join(f'{0:3d}' for _ in range(7)))
    for bond in graph.bonds:
        lines.append(f'{index[bond.a]:3d}{index[bond.b]:3d}{bond.order:3d}{STYLE_CODES[bond.style]:3d}{0:3d}{0:3d}{0:3d}')
    charges=[(index[a.id],a.charge) for a in graph.atoms if a.charge]
    isotopes=[(index[a.id],a.isotope) for a in graph.atoms if a.isotope is not None]
    lines.extend(property_rows('CHG',charges))
    lines.extend(property_rows('ISO',isotopes))
    lines.append('M  END')
    return ('\n'.join(lines)+'\n').encode('utf-8')


def parse_properties(lines,atoms):
    ended=False
    seen_channels=set()
    entries_seen={'CHG':set(),'ISO':set()}
    for line in lines:
        if line.rstrip()=='M  END':
            ended=True
            break
        if not line.strip():
            continue
        values=line.split()
        if len(values)<3 or values[:2] not in (['M','CHG'],['M','ISO']):
            raise InputError('This basic V2000 reader accepts M CHG and M ISO properties only; use native JSON for unsupported query/radical records.')
        kind=values[1]
        try:
            count=int(values[2])
        except ValueError as error:
            raise InputError('Malformed MOL property count.') from error
        if not 1<=count<=8 or len(values)!=3+2*count:
            raise InputError('A V2000 charge/isotope property row must contain one to eight complete pairs.')
        if kind not in seen_channels:
            for atom in atoms:
                atom['charge' if kind=='CHG' else 'isotope']=0 if kind=='CHG' else None
            seen_channels.add(kind)
        for offset in range(count):
            try:
                atom_index=int(values[3+2*offset])
                value=int(values[4+2*offset])
            except ValueError as error:
                raise InputError('A V2000 property pair is not integral.') from error
            if not 1<=atom_index<=len(atoms) or atom_index in entries_seen[kind]:
                raise InputError('A MOL property repeats or names an unavailable atom.')
            entries_seen[kind].add(atom_index)
            if kind=='CHG':
                if not -3<=value<=3:
                    raise InputError('The supported graph formal-charge range is -3 through +3.')
                atoms[atom_index-1]['charge']=value
            else:
                if not 1<=value<=250:
                    raise InputError('Explicit isotope mass number is outside the supported graph range.')
                atoms[atom_index-1]['isotope']=value
    if not ended:
        raise InputError('The MOL connection table is missing M END.')


def decode_mol(source,frame):
    data=read_bytes(source,MAX_MOL)
    try:
        lines=data.decode('utf-8-sig').replace('\r\n','\n').splitlines()
    except UnicodeDecodeError as error:
        raise InputError('This basic MOL reader accepts UTF-8 text.') from error
    if len(lines)<5 or 'V2000' not in lines[3] or 'V3000' in lines[3]:
        raise InputError('Use a basic 2D V2000 MOL file, or native graph JSON.')
    na=int_field(lines[3],0,3,'atom count')
    nb=int_field(lines[3],3,6,'bond count')
    if not 1<=na<=120 or not 0<=nb<=180:
        raise InputError('The MOL atom/bond count exceeds the supported graph limits.')
    if len(lines)<4+na+nb+1:
        raise InputError('The MOL connection table is incomplete.')
    atoms=[]
    coordinates=[]
    warnings=[]
    for i,line in enumerate(lines[4:4+na],1):
        if len(line)<34:
            raise InputError('A V2000 atom row is shorter than its coordinate/symbol fields.')
        x=float_field(line,0,10,'atom x')
        y=float_field(line,10,20,'atom y')
        z=float_field(line,20,30,'atom z')
        if abs(z)>1e-8:
            raise InputError('This normal paper workbench imports 2D MOL depictions only, not 3D conformations.')
        element=line[31:34].strip()
        if element not in ELEMENTS:
            raise InputError('The MOL contains an unsupported query, pseudoatom or element symbol.')
        mass_difference=int_field(line,34,36,'legacy mass difference')
        if mass_difference:
            raise InputError('Use explicit M ISO records instead of legacy relative isotope offsets.')
        code=int_field(line,36,39,'legacy charge')
        if code not in CHARGE_CODES:
            raise InputError('Radical charge code 4 and unknown charge codes are outside this basic MOL reader.')
        parity=int_field(line,39,42,'atom stereo parity')
        if parity:
            warnings.append(f'Atom {i} has parity metadata; the normal reader retains wedge evidence but does not assign CIP.')
        hcode=int_field(line,42,45,'hydrogen count')
        if not 0<=hcode<=5:
            raise InputError('Only the basic V2000 H0–H4 query field is supported.')
        atoms.append({'id':'m'+str(i),'element':element,'charge':CHARGE_CODES[code],'isotope':None,
                      'hydrogens':None if hcode==0 else hcode-1,'xy':[x,-y],
                      'source':None,'role':'user-drawn','label':'','note':'Imported V2000 atom; no original paper anchor.'})
        coordinates.append((x,-y))
    bonds=[]
    for i,line in enumerate(lines[4+na:4+na+nb],1):
        a=int_field(line,0,3,'first bond atom')
        b=int_field(line,3,6,'second bond atom')
        order=int_field(line,6,9,'bond order')
        stereo=int_field(line,9,12,'bond style')
        if not 1<=a<=na or not 1<=b<=na or a==b:
            raise InputError('A MOL bond references an unavailable or identical endpoint.')
        if order not in (1,2,3):
            raise InputError('This reader needs explicit single/double/triple bonds; aromatic/query bond codes are outside scope.')
        if stereo not in CODE_STYLES or (stereo and order!=1):
            raise InputError('Only plain bonds and single-bond up/down/either drawing styles are supported.')
        bonds.append({'id':'mb'+str(i),'a':'m'+str(a),'b':'m'+str(b),'order':order,'style':CODE_STYLES[stereo]})
    parse_properties(lines[4+na+nb:],atoms)
    xs=[p[0] for p in coordinates]
    ys=[p[1] for p in coordinates]
    span_x=max(xs)-min(xs)
    span_y=max(ys)-min(ys)
    usable_x=max(frame.shape[1]-50,1)
    usable_y=max(frame.shape[0]-50,1)
    scale=min(usable_x/max(span_x,1),usable_y/max(span_y,1),80)
    center_x=(min(xs)+max(xs))/2
    center_y=(min(ys)+max(ys))/2
    for atom in atoms:
        atom['xy']=[frame.shape[1]/2+(atom['xy'][0]-center_x)*scale,
                    frame.shape[0]/2+(atom['xy'][1]-center_y)*scale]
    graph=Graph.read({'title':lines[0].strip() or 'Imported MOL drawing','atoms':atoms,'bonds':bonds,
                      'notes':'Imported 2D V2000 drawing. Positions were fitted to the canvas. Original paper anchors are absent; stereo identity is not assigned.'},frame)
    return graph,{'warnings':warnings,'coordinate_fit_px_per_mol_unit':scale,
                  'source_anchors_imported':False,'scope':'Basic 2D V2000 connection tables, M CHG/M ISO and wedge drawing styles only. Not a general SDF, query or stereochemical reader.'}
