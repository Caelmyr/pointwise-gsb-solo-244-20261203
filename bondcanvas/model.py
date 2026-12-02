"""A small explicit graph model anchored to original paper pixels."""
from dataclasses import dataclass,replace
from hashlib import sha256
import json,re
import numpy as np
from .values import InputError,mapping,sequence,value_range,integer,text_value,member,boolean

ELEMENTS=('H','B','C','N','O','F','Si','P','S','Cl','Br','I')
BOND_ORDERS=(1,2,3)
BOND_STYLES=('plain','wedge','hashed','wavy')
ATOM_ROLES=('source-mark','user-drawn','unresolved')
DOC_SCHEMA='bondcanvas-graph-1'
MAX_ATOMS=120
MAX_BONDS=180
IDENTITY=re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,47}\Z')


def identity(value,label):
    if not isinstance(value,str) or not IDENTITY.fullmatch(value):
        raise InputError(f'{label} must start with a letter and contain at most 48 letters, numbers, underscores or hyphens.')
    return value


def coordinate(value,label,shape,*,outside=False):
    raw=sequence(value,label,2,2)
    h,w=shape
    margin=max(h,w)*2 if outside else 0
    return (value_range(raw[0],label+' x',-margin,w-1+margin),
            value_range(raw[1],label+' y',-margin,h-1+margin))


def plain_data(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':'))


@dataclass(frozen=True)
class Atom:
    id:str
    element:str
    xy:tuple
    source:tuple|None
    charge:int
    isotope:int|None
    hydrogens:int|None
    label:str
    source_box:tuple|None
    role:str
    note:str

    @classmethod
    def read(cls,raw,shape):
        p=mapping(raw,'Atom mark')
        key=identity(p.get('id'),'Atom ID')
        element=member(p.get('element','C'),(*ELEMENTS,'?'),'Element')
        xy=coordinate(p.get('xy'),'Editable atom position',shape,outside=True)
        source=coordinate(p['source'],'Original atom anchor',shape) if p.get('source') is not None else None
        charge=integer(p.get('charge',0),'Formal charge',-3,3)
        isotope=None if p.get('isotope') is None else integer(p['isotope'],'Explicit isotope mass number',1,250)
        hydrogens=None if p.get('hydrogens') is None else integer(p['hydrogens'],'Explicit attached hydrogens',0,8)
        label=text_value(p.get('label',''),'Displayed atom label',32,required=False)
        source_box=None
        if p.get('source_box') is not None:
            box=sequence(p['source_box'],'Original label box',4,4)
            x1=value_range(box[0],'Label box left',0,shape[1]-1)
            y1=value_range(box[1],'Label box top',0,shape[0]-1)
            x2=value_range(box[2],'Label box right',x1+.01,shape[1])
            y2=value_range(box[3],'Label box bottom',y1+.01,shape[0])
            source_box=(x1,y1,x2,y2)
        role=member(p.get('role','source-mark' if source is not None else 'user-drawn'),ATOM_ROLES,'Atom source role')
        if role=='source-mark' and source is None:
            raise InputError('A source-mark atom needs its actual original pixel anchor.')
        if element=='?' and role!='unresolved':
            role='unresolved'
        note=text_value(p.get('note',''),'Atom note',320,required=False)
        if element=='H' and hydrogens not in (None,0):
            raise InputError('An explicit hydrogen atom cannot itself carry attached hydrogens.')
        if isotope is not None and element=='?':
            raise InputError('An unresolved element cannot claim a particular isotope.')
        return cls(key,element,xy,source,charge,isotope,hydrogens,label,source_box,role,note)

    def payload(self):
        return {'id':self.id,'element':self.element,'xy':list(self.xy),'source':list(self.source) if self.source else None,
                'charge':self.charge,'isotope':self.isotope,'hydrogens':self.hydrogens,'label':self.label,
                'source_box':list(self.source_box) if self.source_box else None,'role':self.role,'note':self.note}

    def literal_signature(self,include_h=True):
        base=(self.element,self.charge,self.isotope)
        return (*base,self.hydrogens) if include_h else base


@dataclass(frozen=True)
class Bond:
    id:str
    a:str
    b:str
    order:int
    style:str
    source_path:tuple
    note:str

    @classmethod
    def read(cls,raw,atom_ids,shape):
        p=mapping(raw,'Bond mark')
        key=identity(p.get('id'),'Bond ID')
        a=identity(p.get('a'),'First bond atom')
        b=identity(p.get('b'),'Second bond atom')
        if a not in atom_ids or b not in atom_ids:
            raise InputError('Every bond endpoint must be an existing atom in this drawing.')
        if a==b:
            raise InputError('A molecular bond cannot connect an atom to itself.')
        order=integer(p.get('order',1),'Bond order',1,3)
        style=member(p.get('style','plain'),BOND_STYLES,'Bond drawing style')
        if style!='plain' and order!=1:
            raise InputError('The basic drawing model uses wedge, hashed and wavy styles only for single bonds.')
        raw_path=sequence(p.get('source_path',[]),'Original bond trace',0,32)
        path=tuple(coordinate(v,'Original bond trace point',shape) for v in raw_path)
        if len(path)==1:
            raise InputError('An original bond trace needs zero or at least two points.')
        note=text_value(p.get('note',''),'Bond note',320,required=False)
        return cls(key,a,b,order,style,path,note)

    def payload(self):
        return {'id':self.id,'a':self.a,'b':self.b,'order':self.order,'style':self.style,
                'source_path':[list(v) for v in self.source_path],'note':self.note}

    def pair(self):
        return tuple(sorted((self.a,self.b)))


@dataclass(frozen=True)
class Graph:
    title:str
    shape:tuple
    atoms:tuple
    bonds:tuple
    original_sha256:str
    synthetic:bool
    notes:str

    @classmethod
    def read(cls,raw,frame=None):
        p=mapping(raw,'Editable paper structure graph')
        if p.get('schema',DOC_SCHEMA)!=DOC_SCHEMA:
            raise InputError('Unsupported paper structure graph schema.')
        if frame is not None:
            shape=frame.shape
            original=frame.metadata.original_sha256
            claimed=p.get('original_sha256',original)
            if claimed!=original:
                raise InputError('This graph is anchored to different original image bytes.')
            synthetic=frame.metadata.synthetic
        else:
            sizes=sequence(p.get('shape'),'Original [height,width]',2,2)
            shape=tuple(integer(v,'Original dimension',8,1024) for v in sizes)
            if shape[0]*shape[1]>750000:
                raise InputError('Original detector pixel budget exceeded.')
            original=p.get('original_sha256')
            if not isinstance(original,str) or not re.fullmatch(r'[0-9a-f]{64}',original):
                raise InputError('A standalone graph must bind its original SHA-256.')
            synthetic=boolean(p.get('synthetic',False),'Synthetic drawing declaration')
        atoms=tuple(Atom.read(row,shape) for row in sequence(p.get('atoms',[]),'Atom marks',0,MAX_ATOMS))
        ids=[a.id for a in atoms]
        if len(set(ids))!=len(ids):
            raise InputError('Atom IDs must be unique within one editable graph.')
        bonds=tuple(Bond.read(row,set(ids),shape) for row in sequence(p.get('bonds',[]),'Bond marks',0,MAX_BONDS))
        bids=[b.id for b in bonds]
        if len(set(bids))!=len(bids):
            raise InputError('Bond IDs must be unique within one editable graph.')
        pairs=[b.pair() for b in bonds]
        if len(set(pairs))!=len(pairs):
            raise InputError('Represent a multiple bond by its order, not repeated endpoint pairs.')
        title=text_value(p.get('title','Paper structure'),'Drawing title',120)
        notes=text_value(p.get('notes',''),'Drawing notes',1200,required=False)
        return cls(title,tuple(shape),atoms,bonds,original,synthetic,notes)

    def payload(self):
        return {'schema':DOC_SCHEMA,'title':self.title,'shape':list(self.shape),'original_sha256':self.original_sha256,
                'synthetic':self.synthetic,'atoms':[a.payload() for a in self.atoms],
                'bonds':[b.payload() for b in self.bonds],'notes':self.notes}

    def fingerprint(self):
        return sha256(plain_data(self.payload()).encode()).hexdigest()

    def atom_map(self):
        return {a.id:a for a in self.atoms}

    def bond_map(self):
        return {b.id:b for b in self.bonds}

    def adjacency(self):
        out={a.id:{} for a in self.atoms}
        for bond in self.bonds:
            out[bond.a][bond.b]=bond
            out[bond.b][bond.a]=bond
        return out

    def with_positions(self,positions):
        unknown=set(positions)-set(self.atom_map())
        if unknown:
            raise InputError('Position edits refer to an atom outside this drawing.')
        atoms=tuple(replace(a,xy=coordinate(positions[a.id],'New editable atom position',self.shape,outside=True))
                    if a.id in positions else a for a in self.atoms)
        return replace(self,atoms=atoms)

    def subset(self,identities,title=None):
        chosen=set(identities)
        if not chosen<=set(self.atom_map()):
            raise InputError('A graph selection names an unknown atom.')
        if not chosen:
            raise InputError('Choose at least one atom for this graph selection.')
        return replace(self,title=title or self.title+' selection',atoms=tuple(a for a in self.atoms if a.id in chosen),
                       bonds=tuple(b for b in self.bonds if b.a in chosen and b.b in chosen))
