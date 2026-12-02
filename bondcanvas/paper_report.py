"""Readable paper/source graph sheets from retained originals and snapshots."""
from io import BytesIO
from math import ceil
import json
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from .render import diagram_image,inspection_view,png_bytes
from .chemistry import formula_for,valence_report
from .topology import topology_report
from .geometry import geometry_report
from .values import InputError,text_value,integer

PAGE=(1240,1754)
PAPER=(250,249,243)
INK=(35,49,57)
ACCENT=(24,110,104)
MARGIN=65


class Sheet:
    def __init__(self,title,subtitle=''):
        self.image=Image.new('RGB',PAGE,PAPER)
        self.draw=ImageDraw.Draw(self.image)
        self.y=MARGIN
        self.text(title,38,ACCENT)
        self.text(subtitle,16,(85,102,105))
        self.y+=15

    def text(self,value,size=19,color=INK,gap=9):
        value=str(value)
        font=ImageFont.load_default(size=size)
        width=PAGE[0]-2*MARGIN
        words=value.split()
        line=''
        lines=[]
        for word in words:
            trial=(line+' '+word).strip()
            if self.draw.textbbox((0,0),trial,font=font)[2]>width and line:
                lines.append(line)
                line=word
            else:
                line=trial
        if line or not lines:
            lines.append(line)
        for row in lines:
            if self.y+size>PAGE[1]-MARGIN:
                return
            self.draw.text((MARGIN,self.y),row,font=font,fill=color)
            self.y+=size+gap

    def picture(self,image,max_height=490):
        if isinstance(image,np.ndarray):
            image=Image.fromarray(image)
        if image.mode=='RGBA':
            base=Image.new('RGBA',image.size,(*PAPER,255))
            image=Image.alpha_composite(base,image).convert('RGB')
        scale=min((PAGE[0]-2*MARGIN)/image.width,max_height/image.height)
        size=(max(1,int(image.width*scale)),max(1,int(image.height*scale)))
        resized=image.resize(size,Image.Resampling.LANCZOS)
        left=(PAGE[0]-size[0])//2
        self.image.paste(resized,(left,self.y))
        self.y+=size[1]+16

    def table(self,rows):
        for label,value in rows:
            if self.y>PAGE[1]-MARGIN-36:
                break
            self.text(str(label)+': '+str(value),18,gap=6)

    def footer(self,number,total,fingerprint):
        font=ImageFont.load_default(size=14)
        self.draw.line((MARGIN,PAGE[1]-58,PAGE[0]-MARGIN,PAGE[1]-58),fill=(174,192,184),width=1)
        self.draw.text((MARGIN,PAGE[1]-45),f'BondCanvas / page {number} of {total} / {fingerprint[:32]}',font=font,fill=(75,105,102))


def summary_rows(graph):
    formula=formula_for(graph)
    topology=topology_report(graph)
    valence=valence_report(graph)
    geometry=geometry_report(graph)
    return [('Manual graph',f'{len(graph.atoms)} atoms / {len(graph.bonds)} bonds'),
            ('Supported formula',formula['formula'] or 'unresolved under supported valence model'),
            ('Total formal charge',formula['total_formal_charge']),
            ('Connected components',topology['component_count']),('Graph cycle rank',topology['cycle_rank']),
            ('Valence states',json.dumps(valence['status_counts'],sort_keys=True)),
            ('Drawing label overlaps',len(geometry['overlapping_labels'])),
            ('Unjoined line crossings',len(geometry['unjoined_bond_crossings'])),
            ('Original anchors',sum(a.source is not None for a in graph.atoms)),
            ('Synthetic original',graph.synthetic)]


def current_sheets(frame,graph,title=None):
    title=text_value(title or graph.title,'Paper report title',120)
    first=Sheet(title,'Original paper image and its explicit manual structure graph')
    first.text('ORIGINAL IMAGE',19,ACCENT)
    first.picture(inspection_view(frame),430)
    first.text('EDITABLE GRAPH',19,ACCENT)
    first.picture(diagram_image(graph),430)
    first.table(summary_rows(graph))
    pages=[first]
    atom_rows=[]
    for atom in graph.atoms:
        source=f'({atom.source[0]:.2f}, {atom.source[1]:.2f})' if atom.source else 'no original anchor'
        isotope=str(atom.isotope) if atom.isotope else 'unspecified'
        h=str(atom.hydrogens) if atom.hydrogens is not None else 'infer if supported'
        atom_rows.append((atom.id,f'{atom.element}; charge {atom.charge}; isotope {isotope}; H {h}; original {source}; {atom.role}'))
    for offset in range(0,len(atom_rows),18):
        sheet=Sheet(title+' / atom ledger',f'Atom rows {offset+1} through {min(offset+18,len(atom_rows))}; declared fields and source anchors')
        sheet.table(atom_rows[offset:offset+18])
        sheet.y+=18
        sheet.text('Atom labels and anchors are manual transcriptions. A visible original pixel does not certify the assigned element.',17,(104,80,52))
        pages.append(sheet)
    bond_rows=[]
    for bond in graph.bonds:
        bond_rows.append((bond.id,f'{bond.a} -- {bond.b}; order {bond.order}; style {bond.style}; original trace points {len(bond.source_path)}'))
    for offset in range(0,len(bond_rows),24):
        sheet=Sheet(title+' / bond ledger',f'Bond rows {offset+1} through {min(offset+24,len(bond_rows))}; literal endpoint graph')
        sheet.table(bond_rows[offset:offset+24])
        sheet.y+=18
        sheet.text('Wedge/hashed glyphs are retained drawing evidence. The normal report does not assign R/S, E/Z, reaction mechanism or stereochemical identity.',17,(104,80,52))
        pages.append(sheet)
    fingerprint=graph.fingerprint()
    total=len(pages)
    for number,sheet in enumerate(pages,1):
        sheet.footer(number,total,fingerprint)
    return [sheet.image for sheet in pages]


def pdf_bytes(frame,graph,title=None):
    pages=current_sheets(frame,graph,title)
    stream=BytesIO()
    pages[0].save(stream,'PDF',resolution=150,save_all=True,append_images=pages[1:],title=title or graph.title)
    return stream.getvalue()


def contact_sheet(frame,graph,params=None):
    params=params or {}
    count=integer(params.get('maximum_atom_cards',12),'Original atom cards',1,24)
    half=integer(params.get('card_half_width',22),'Original atom card half width',8,48)
    atoms=[a for a in graph.atoms if a.source is not None][:count]
    if not atoms:
        raise InputError('The graph has no original atom anchors for an atom contact sheet.')
    columns=min(3,len(atoms))
    rows=ceil(len(atoms)/columns)
    canvas=Image.new('RGB',(columns*300+30,rows*275+80),PAPER)
    draw=ImageDraw.Draw(canvas)
    draw.text((15,12),'BondCanvas / original atom anchors',font=ImageFont.load_default(size=26),fill=ACCENT)
    native=inspection_view(frame)
    for i,atom in enumerate(atoms):
        ix,iy=[int(round(v)) for v in atom.source]
        left=max(0,ix-half)
        right=min(frame.shape[1],ix+half+1)
        top=max(0,iy-half)
        bottom=min(frame.shape[0],iy+half+1)
        crop=Image.fromarray(native[top:bottom,left:right])
        tile=Image.new('RGB',(290,260),(255,253,246))
        tile_draw=ImageDraw.Draw(tile)
        enlarged=crop.resize((220,200),Image.Resampling.NEAREST)
        tile.paste(enlarged,(35,27))
        tile_draw.text((12,5),atom.id+' / '+atom.element,font=ImageFont.load_default(size=18),fill=INK)
        x=35+(atom.source[0]-left+.5)*220/crop.width
        y=27+(atom.source[1]-top+.5)*200/crop.height
        tile_draw.ellipse((x-5,y-5,x+5,y+5),outline=ACCENT,width=2)
        tile_draw.text((12,235),f'Original {atom.source[0]:.2f}, {atom.source[1]:.2f}',font=ImageFont.load_default(size=14),fill=INK)
        canvas.paste(tile,(15+(i%columns)*300,65+(i//columns)*275))
    return png_bytes(np.asarray(canvas))
