"""Typed atomic labels and printed formula counts; this module does not OCR images."""
from collections import Counter
from dataclasses import dataclass
import re
from .model import ELEMENTS
from .chemistry import format_formula
from .values import InputError,text_value

SUBSCRIPTS=str.maketrans('₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻−','01234567890123456789+--')


def normalized(text):
    raw=text_value(text,'Typed chemical label',240)
    return raw.translate(SUBSCRIPTS).replace(' ','').replace('·','.').replace('⋅','.')


def parse_atom_label(text):
    raw=normalized(text)
    if raw=='D':
        return {'element':'H','isotope':2,'charge':0,'hydrogens':0,'label':text,'scope':'Typed atomic abbreviation D, not image recognition.'}
    if raw=='T':
        return {'element':'H','isotope':3,'charge':0,'hydrogens':0,'label':text,'scope':'Typed atomic abbreviation T, not image recognition.'}
    if raw.startswith('[') and raw.endswith(']'):
        raw=raw[1:-1]
    elif raw.startswith('['):
        raw=re.sub(r'^\[(\d+[A-Z][a-z]?)\]',r'\1',raw)
    match=re.fullmatch(r'(\d{1,3})?([A-Z][a-z]?)(?:H(\d*))?(?:\^([1-3])?([+-])|([+-]))?',raw)
    if match is None:
        raise InputError('Use one atomic label such as C, OH, NH4+, 13CH3 or O^2-. Condensed groups are not parsed as single atoms.')
    mass,element,h,charge_number,charge_sign,sign=match.groups()
    if element not in ELEMENTS:
        raise InputError('This typed atom is outside the supported elementary organic element set.')
    isotope=int(mass) if mass else None
    if isotope is not None and not 1<=isotope<=250:
        raise InputError('Explicit isotope mass number is outside the supported label range.')
    has_h=bool(re.search(r'H\d*',raw[len(mass or '')+len(element):]))
    hydrogens=(int(h) if h else 1) if has_h else None
    if hydrogens is not None and not 0<=hydrogens<=8:
        raise InputError('The typed attached-H count exceeds the supported graph field.')
    charge=(int(charge_number) if charge_number else 1)*(1 if (charge_sign or sign)=='+' else -1) if charge_sign or sign else 0
    if element=='H':
        hydrogens=0
    return {'element':element,'isotope':isotope,'charge':charge,'hydrogens':hydrogens,'label':text,
            'scope':'Explicit typed label only. Its original glyph and chemical context remain manual evidence.'}


@dataclass(frozen=True)
class Formula:
    ordinary:dict
    isotopes:dict
    charge:int
    source:str

    def canonical(self):
        return format_formula(self.ordinary,self.isotopes,self.charge)

    def payload(self):
        return {'source_text':self.source,'formula':self.canonical(),'element_counts':self.ordinary,
                'explicit_isotopes':[{'element':k[0],'mass_number':k[1],'count':v} for k,v in sorted(self.isotopes.items())],
                'formal_charge':self.charge,'scope':'Typed composition only; not a molecular connectivity or stereochemical identity.'}


class FormulaReader:
    def __init__(self,text):
        self.original=text
        self.text=normalized(text)
        self.index=0
        self.depth=0

    def count(self):
        match=re.match(r'\d+',self.text[self.index:])
        if match is None:
            return 1
        token=match.group()
        self.index+=len(token)
        value=int(token)
        if value<1 or value>10000:
            raise InputError('Formula counts must be positive and at most 10000.')
        return value

    def symbol(self):
        match=re.match(r'[A-Z][a-z]?',self.text[self.index:])
        if match is None:
            raise InputError('Expected an element symbol in the printed formula.')
        token=match.group()
        self.index+=len(token)
        if token not in ELEMENTS:
            raise InputError('A printed formula element is outside the supported organic label set.')
        return token

    def group(self,closing=None):
        counts=Counter()
        items=0
        while self.index<len(self.text):
            char=self.text[self.index]
            if closing is not None and char==closing:
                if not counts:
                    raise InputError('A printed formula parenthesis cannot contain an empty group.')
                self.index+=1
                return counts
            if char in '.)':
                if closing is not None:
                    raise InputError('A printed formula group closes incorrectly.')
                break
            if char=='(':
                self.index+=1
                self.depth+=1
                if self.depth>8:
                    raise InputError('Printed formula nesting exceeds eight groups.')
                nested=self.group(')')
                self.depth-=1
                multiplier=self.count()
                counts.update({k:v*multiplier for k,v in nested.items()})
            elif char=='[':
                self.index+=1
                mass_match=re.match(r'\d+',self.text[self.index:])
                if mass_match is None:
                    raise InputError('Square brackets in this formula reader contain an explicit isotope, for example [13C].')
                mass=int(mass_match.group())
                self.index+=len(mass_match.group())
                if not 1<=mass<=250:
                    raise InputError('Invalid isotope mass number in the printed formula.')
                element=self.symbol()
                if self.index>=len(self.text) or self.text[self.index]!=']':
                    raise InputError('Close the explicit isotope token before its atom count.')
                self.index+=1
                counts[(element,mass)]+=self.count()
            elif char.isupper():
                element=self.symbol()
                counts[(element,None)]+=self.count()
            else:
                raise InputError('Unsupported printed formula token. Use element counts, parentheses and explicit isotope tokens.')
            items+=1
            if items>120:
                raise InputError('Printed formula has too many terms.')
        if closing is not None:
            raise InputError('A printed formula parenthesis is not closed.')
        return counts

    def read(self):
        charge=0
        match=re.search(r'\^([1-9]\d*)?([+-])$',self.text)
        if match is not None:
            charge=(int(match.group(1)) if match.group(1) else 1)*(1 if match.group(2)=='+' else -1)
            self.text=self.text[:match.start()]
        elif self.text.endswith(('+','-')):
            charge=1 if self.text[-1]=='+' else -1
            self.text=self.text[:-1]
        if abs(charge)>100:
            raise InputError('Printed formula charge exceeds the supported range.')
        total=Counter()
        while self.index<len(self.text):
            coefficient=1
            if self.text[self.index].isdigit():
                coefficient=self.count()
            before=self.index
            group=self.group()
            if self.index==before:
                raise InputError('A printed formula component is empty.')
            total.update({k:v*coefficient for k,v in group.items()})
            if self.index<len(self.text):
                if self.text[self.index]!='.':
                    raise InputError('Unexpected printed formula closing token.')
                self.index+=1
                if self.index==len(self.text):
                    raise InputError('The printed formula ends with an empty component.')
        if not total:
            raise InputError('The printed formula has no atoms.')
        ordinary={element:int(n) for (element,mass),n in total.items() if mass is None}
        isotopes={(element,mass):int(n) for (element,mass),n in total.items() if mass is not None}
        return Formula(ordinary,isotopes,charge,self.original)


def parse_formula(text):
    return FormulaReader(text).read()


def compare_printed_formula(graph_formula,text):
    parsed=parse_formula(text)
    complete=graph_formula['complete_under_supported_model']
    graph_isotopes={(row['element'],row['mass_number']):row['count'] for row in graph_formula['explicit_isotopes']}
    same=complete and parsed.ordinary==graph_formula['known_element_counts'] and parsed.isotopes==graph_isotopes and parsed.charge==graph_formula['total_formal_charge']
    return {'printed':parsed.payload(),'graph_formula_complete':complete,'matches_complete_graph_formula':bool(same) if complete else None,
            'warning':'Composition agreement does not confirm the manually assigned bonds or stereo interpretation.'}
