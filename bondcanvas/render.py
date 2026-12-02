"""Plain diagram raster/SVG rendering and actual original-anchor overlays."""
from io import BytesIO
import html,math
import numpy as np
from PIL import Image,ImageDraw
from .chemistry import atom_display,atom_valence
from .geometry import font_for,label_boxes,clip_ends
from .values import InputError,integer,value_range

COLORS={'C':(35,43,53),'H':(75,82,90),'N':(37,89,161),'O':(184,53,61),'F':(48,130,95),
        'Cl':(48,130,95),'Br':(144,73,42),'I':(111,64,145),'S':(161,122,32),'P':(190,102,42),'?':(166,93,47)}


def png_bytes(rgb):
    output=BytesIO()
    Image.fromarray(np.asarray(rgb,dtype=np.uint8)).save(output,format='PNG')
    return output.getvalue()


def image_plane(values,support,params=None):
    params=params or {}
    data=np.asarray(values,dtype=float)
    valid=np.asarray(support,dtype=bool)&np.isfinite(data)
    finite=data[valid]
    low=value_range(params.get('low',float(np.percentile(finite,1)) if len(finite) else 0),'Display low',-1e9,1e9)
    high=value_range(params.get('high',float(np.percentile(finite,99)) if len(finite) else 1),'Display high',low,1e9)
    if high<=low:
        high=low+1
    level=np.zeros(data.shape,dtype=float)
    level[valid]=np.clip((data[valid]-low)/(high-low),0,1)
    rgb=np.repeat(np.round(255*level).astype(np.uint8)[:,:,None],3,axis=2)
    yy,xx=np.mgrid[:data.shape[0],:data.shape[1]]
    hatch=((xx+yy)//5)%2==0
    rgb[~valid&hatch]=[167,165,155]
    rgb[~valid&~hatch]=[105,110,116]
    return rgb


def inspection_view(frame,params=None):
    rgb=frame.rgb.copy()
    yy,xx=np.mgrid[:frame.shape[0],:frame.shape[1]]
    hatch=((xx+yy)//5)%2==0
    rgb[~frame.valid&hatch]=[172,167,153]
    rgb[~frame.valid&~hatch]=[98,105,115]
    return rgb


def result_image(arrays,params=None):
    params=params or {}
    key=params.get('layer','main')
    if key not in arrays:
        raise InputError('Choose an existing saved numeric plane.')
    return image_plane(arrays[key],arrays['support'],params)


def bond_primitives(first,last,bond,width=2):
    a=np.asarray(first,dtype=float)
    b=np.asarray(last,dtype=float)
    d=b-a
    length=float(np.linalg.norm(d))
    if length<1:
        return []
    normal=np.array([-d[1],d[0]])/length
    if bond.style=='wedge':
        return [('polygon',[a,b+normal*6,b-normal*6],width)]
    if bond.style=='hashed':
        result=[]
        for fraction in np.linspace(.1,.95,8):
            center=a+fraction*d
            half=.5+fraction*5
            result.append(('line',[center-normal*half,center+normal*half],width))
        return result
    if bond.style=='wavy':
        points=[]
        for fraction in np.linspace(0,1,max(16,int(length/2))):
            points.append(a+fraction*d+normal*2.5*math.sin(fraction*math.pi*10))
        return [('line',points,width)]
    offsets=[0] if bond.order==1 else [-3,3] if bond.order==2 else [-4,0,4]
    return [('line',[a+normal*offset,b+normal*offset],width) for offset in offsets]


def diagram_image(graph,params=None):
    params=params or {}
    width,height=graph.shape[1],graph.shape[0]
    background=(250,248,240,0) if params.get('transparent',False) else (250,248,240,255)
    image=Image.new('RGBA',(width,height),background)
    draw=ImageDraw.Draw(image)
    atoms=graph.atom_map()
    adjacency=graph.adjacency()
    boxes={row['atom_id']:row for row in label_boxes(graph,params)}
    font=font_for(params.get('font_size',20))
    for bond in graph.bonds:
        first,last=clip_ends(atoms[bond.a].xy,atoms[bond.b].xy,boxes.get(bond.a),boxes.get(bond.b))
        for kind,points,line_width in bond_primitives(first,last,bond):
            xy=[tuple(float(v) for v in point) for point in points]
            if kind=='polygon':
                draw.polygon(xy,fill=(38,44,53,255))
            else:
                draw.line(xy,fill=(38,44,53,255),width=line_width,joint='curve')
    highlights=set(params.get('highlight_atoms',[]))
    for atom in graph.atoms:
        if atom.id in highlights:
            x,y=atom.xy
            draw.ellipse((x-11,y-11,x+11,y+11),outline=(18,149,137,255),width=3)
        box=boxes.get(atom.id)
        if box is None:
            continue
        text=box['text']
        bbox=box['font_bbox']
        x,y=atom.xy
        tw=bbox[2]-bbox[0]
        th=bbox[3]-bbox[1]
        draw.rectangle((box['left'],box['top'],box['right'],box['bottom']),fill=background)
        color=COLORS.get(atom.element,(80,74,68))
        draw.text((x-tw/2-bbox[0],y-th/2-bbox[1]),text,font=font,fill=(*color,255))
    if params.get('atom_ids',False):
        small=font_for(10)
        for atom in graph.atoms:
            draw.text((atom.xy[0]+4,atom.xy[1]+5),atom.id,font=small,fill=(67,117,130,255))
    return np.asarray(image)


def diagram_svg(graph,params=None):
    params=params or {}
    atoms=graph.atom_map()
    boxes={row['atom_id']:row for row in label_boxes(graph,params)}
    width,height=graph.shape[1],graph.shape[0]
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">']
    if not params.get('transparent',False):
        parts.append(f'<rect width="{width}" height="{height}" fill="#faf8f0"/>')
    for bond in graph.bonds:
        first,last=clip_ends(atoms[bond.a].xy,atoms[bond.b].xy,boxes.get(bond.a),boxes.get(bond.b))
        parts.append(f'<g data-bond="{html.escape(bond.id)}">')
        for kind,points,line_width in bond_primitives(first,last,bond):
            values=' '.join(f'{p[0]:.4f},{p[1]:.4f}' for p in points)
            if kind=='polygon':
                parts.append(f'<polygon points="{values}" fill="#262c35"/>')
            else:
                parts.append(f'<polyline points="{values}" fill="none" stroke="#262c35" stroke-width="{line_width}"/>')
        parts.append('</g>')
    size=integer(params.get('font_size',20),'Atom label font size',10,40)
    for atom in graph.atoms:
        box=boxes.get(atom.id)
        if box is None:
            continue
        color=COLORS.get(atom.element,(80,74,68))
        fill='#' + ''.join(f'{v:02x}' for v in color)
        parts.append(f'<rect x="{box["left"]:.4f}" y="{box["top"]:.4f}" width="{box["width"]:.4f}" height="{box["height"]:.4f}" fill="#faf8f0"/>')
        text=html.escape(box['text'])
        parts.append(f'<text x="{atom.xy[0]:.4f}" y="{atom.xy[1]:.4f}" font-family="sans-serif" font-size="{size}" text-anchor="middle" dominant-baseline="central" fill="{fill}" data-atom="{html.escape(atom.id)}">{text}</text>')
    if params.get('atom_ids',False):
        for atom in graph.atoms:
            parts.append(f'<text x="{atom.xy[0]+5:.4f}" y="{atom.xy[1]+12:.4f}" font-size="10" fill="#397d86">{html.escape(atom.id)}</text>')
    parts.append('</svg>')
    return ''.join(parts).encode()


def source_overlay_svg(graph):
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{graph.shape[1]}" height="{graph.shape[0]}" viewBox="0 0 {graph.shape[1]} {graph.shape[0]}">']
    atoms=graph.atom_map()
    for bond in graph.bonds:
        if bond.source_path:
            points=bond.source_path
        else:
            first,last=atoms[bond.a].source,atoms[bond.b].source
            points=(first,last) if first is not None and last is not None else ()
        if points:
            values=' '.join(f'{p[0]:.4f},{p[1]:.4f}' for p in points)
            parts.append(f'<polyline points="{values}" fill="none" stroke="#12a999" stroke-width="1" opacity=".7"/>')
    for atom in graph.atoms:
        if atom.source is None:
            continue
        x,y=atom.source
        parts.append(f'<circle cx="{x:.4f}" cy="{y:.4f}" r="5" fill="none" stroke="#12a999" stroke-width="1.4"/>')
        parts.append(f'<text x="{x+5:.4f}" y="{y-6:.4f}" font-family="sans-serif" font-size="10" fill="#096f68">{html.escape(atom.id)}</text>')
    parts.append('</svg>')
    return ''.join(parts).encode()
