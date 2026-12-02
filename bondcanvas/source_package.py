"""Human-readable source bundles and lossless original pixel detail packets."""
from io import BytesIO
from zipfile import ZipFile,ZIP_DEFLATED
import json
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image
from .store import hash_data,json_text
from .graphio import encode_graph,encode_atoms,encode_bonds
from .render import png_bytes,diagram_image,diagram_svg,source_overlay_svg,inspection_view
from .inventory import graph_inventory
from .chemistry import formula_for,valence_report
from .topology import topology_report
from .geometry import geometry_report
from .values import InputError,integer

MAX_PACKET=55*1024**2


def write_packet(files,description):
    if not files:
        raise InputError('A source packet must contain actual data.')
    if sum(len(v) for v in files.values())>MAX_PACKET:
        raise InputError('The source packet exceeds its expanded byte budget.')
    for name,data in files.items():
        if not isinstance(name,str) or not name or name=='inventory.json':
            raise InputError('A source packet file has an invalid or reserved name.')
        if name.startswith('/') or '\\' in name or any(part in ('','.','..') for part in name.split('/')):
            raise InputError('A source packet file name must be a safe relative path.')
        if not isinstance(data,bytes) or not data:
            raise InputError('Every source packet member must contain nonempty bytes.')
    if len(files)>29:
        raise InputError('A readable source packet contains too many files.')
    inventory={name:{'size':len(data),'sha256':hash_data(data)} for name,data in files.items()}
    manifest={'schema':'bondcanvas-readable-packet-1','description':description,'files':inventory,
              'note':'Readable export, not an editable-project import or an approval certificate.'}
    payload=dict(files)
    payload['inventory.json']=json_text(manifest).encode()
    output=BytesIO()
    with ZipFile(output,'w',compression=ZIP_DEFLATED) as writer:
        for name,data in payload.items():
            writer.writestr(name,data)
    raw=output.getvalue()
    if len(raw)>MAX_PACKET:
        raise InputError('The source packet exceeds its compressed byte budget.')
    return raw


def complete_source_packet(frame,graph):
    inventory=graph_inventory(frame,graph)
    if not inventory['source_bound']:
        raise InputError('Source media must verify before this graph can be packaged.')
    original_name='original-image.bin'
    files={'original/'+original_name:frame.original,'graph.bcg':encode_graph(graph),
           'atoms.csv':encode_atoms(graph),'bonds.csv':encode_bonds(graph),
           'editable-diagram.svg':diagram_svg(graph),'editable-diagram.png':png_bytes(diagram_image(graph)),
           'original-anchors.svg':source_overlay_svg(graph),'original-preview.png':png_bytes(inspection_view(frame)),
           'source-binding.json':json_text(inventory).encode(),
           'basic-structure-report.json':json_text({'formula':formula_for(graph),'valence':valence_report(graph),
                                                   'topology':topology_report(graph),'drawing':geometry_report(graph)}).encode()}
    if frame.support_original is not None:
        files['original/independent-support.bin']=frame.support_original
    return write_packet(files,'Current explicit graph, editable depiction and exact original image/support bytes.')


def crop_bounds(frame,params):
    left=integer(params.get('left',0),'Original detail left',0,frame.shape[1]-1)
    top=integer(params.get('top',0),'Original detail top',0,frame.shape[0]-1)
    right=integer(params.get('right_exclusive',frame.shape[1]),'Original detail right',left+1,frame.shape[1])
    bottom=integer(params.get('bottom_exclusive',frame.shape[0]),'Original detail bottom',top+1,frame.shape[0])
    if right-left<8 or bottom-top<8:
        raise InputError('An original pixel detail needs at least eight pixels on each axis.')
    return left,top,right,bottom


def native_detail(frame,graph,params):
    left,top,right,bottom=crop_bounds(frame,params)
    crop=frame.rgb[top:bottom,left:right]
    support=frame.valid[top:bottom,left:right]
    image=png_bytes(crop)
    mask=BytesIO()
    Image.fromarray(support.astype(np.uint8)*255).save(mask,format='PNG')
    source_atoms=[]
    for atom in graph.atoms:
        if atom.source is None:
            continue
        x,y=atom.source
        visible=left<=x<right and top<=y<bottom
        source_atoms.append({'atom_id':atom.id,'parent_original_xy':[x,y],
                             'detail_xy':[x-left,y-top] if visible else None,'inside_detail':visible,
                             'manual_element':atom.element,'role':atom.role})
    overlay=ET.fromstring(source_overlay_svg(graph))
    overlay.set('width',str(right-left))
    overlay.set('height',str(bottom-top))
    overlay.set('viewBox',f'{left} {top} {right-left} {bottom-top}')
    metadata={'schema':'bondcanvas-native-detail-1','parent_original_sha256':frame.metadata.original_sha256,
              'parent_support_sha256':frame.metadata.support_sha256,'parent_graph_fingerprint':graph.fingerprint(),
              'parent_shape':list(frame.shape),'parent_bounds':[left,top,right,bottom],
              'detail_shape':list(support.shape),'pixel_mapping':'parent x = detail x + left; parent y = detail y + top',
              'detail_sha256':hash_data(image),'detail_support_sha256':hash_data(mask.getvalue()),
              'source_atoms':source_atoms,'synthetic':frame.metadata.synthetic,
              'scope':'Exact native pixel crop, no interpolation, enhancement or new observation. Original graph coordinates remain parent coordinates.'}
    files={'native-detail.png':image,'native-detail-support.png':mask.getvalue(),
           'native-detail-anchors.svg':ET.tostring(overlay,encoding='utf-8'),
           'native-detail.json':json_text(metadata).encode()}
    return write_packet(files,'Lossless original pixel detail with parent coordinate/source evidence.')


def inspect_readable_packet(source):
    data=source.read(MAX_PACKET+1) if hasattr(source,'read') else source
    if not isinstance(data,bytes) or not 1<=len(data)<=MAX_PACKET:
        raise InputError('Choose a readable source packet within its byte limit.')
    from zipfile import BadZipFile
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries=archive.infolist()
            names=[row.filename for row in entries]
            if len(names)!=len(set(names)) or 'inventory.json' not in names or len(names)>30:
                raise InputError('The readable packet repeats files or lacks its inventory.')
            total=0
            for entry in entries:
                if entry.is_dir() or entry.flag_bits&1 or entry.file_size<1 or entry.file_size>MAX_PACKET:
                    raise InputError('The readable source packet has an unsupported member.')
                if entry.filename.startswith('/') or '..' in entry.filename.split('/'):
                    raise InputError('The readable packet contains an unsafe member path.')
                total+=entry.file_size
                if total>MAX_PACKET:
                    raise InputError('The readable source packet exceeds its expanded budget.')
            from .graphio import strict_json
            manifest=strict_json(archive.read('inventory.json'))
            if manifest.get('schema')!='bondcanvas-readable-packet-1':
                raise InputError('Unsupported readable packet schema.')
            claims=manifest.get('files')
            if not isinstance(claims,dict) or set(claims)!=set(names)-{'inventory.json'}:
                raise InputError('Readable packet files disagree with the inventory.')
            checked=[]
            for name,claim in claims.items():
                raw=archive.read(name)
                if not isinstance(claim,dict) or claim.get('size')!=len(raw) or claim.get('sha256')!=hash_data(raw):
                    raise InputError('A readable packet file failed its checksum/size claim.')
                checked.append({'path':name,'size':len(raw),'sha256':hash_data(raw)})
    except (BadZipFile,RuntimeError,KeyError,OSError) as error:
        raise InputError('The readable source packet cannot be read fully.') from error
    return {'verified_inventory':True,'files':checked,'description':manifest.get('description'),
            'note':'Byte inventory verification only. It does not approve manual chemistry assignments or import an editable workspace.'}


def verify_structure_packet(source):
    """Check the readable packet against its graph and retained original, not only its ZIP claims."""
    from .graphio import decode_graph,decode_tables
    from .frame import from_upload
    from .values import mapping
    data=source.read(MAX_PACKET+1) if hasattr(source,'read') else source
    receipt=inspect_readable_packet(data)
    with ZipFile(BytesIO(data)) as archive:
        names=set(archive.namelist())
        required={'graph.bcg','atoms.csv','bonds.csv','source-binding.json','basic-structure-report.json'}
        if not required<=names:
            raise InputError('Choose a complete source/graph packet, rather than a native detail packet.')
        graph=decode_graph(archive.read('graph.bcg'))
        binding=mapping(strict_packet_json(archive,'source-binding.json'),'Source binding report')
        original_claim=mapping(binding.get('original_inventory'),'Original byte inventory')
        media_claim=mapping(original_claim.get('original'),'Original media claim')
        originals=[name for name in names if name.startswith('original/')]
        original_names=[name for name in originals if hash_data(archive.read(name))==media_claim.get('sha256')]
        if len(original_names)!=1:
            raise InputError('The source packet does not identify one original image by its recorded bytes.')
        original_name=original_names[0]
        mask_claim=original_claim.get('independent_support')
        mask=None
        mask_name=None
        if mask_claim is not None:
            mask_claim=mapping(mask_claim,'Original support claim')
            matching=[name for name in originals if name!=original_name and hash_data(archive.read(name))==mask_claim.get('sha256')]
            if len(matching)!=1:
                raise InputError('The independent original support is missing or ambiguous.')
            mask_name=matching[0]
            mask=archive.read(mask_name)
        expected={original_name}|({mask_name} if mask_name else set())
        if set(originals)!=expected:
            raise InputError('The readable packet includes an unclaimed original byte file.')
        frame=from_upload(archive.read(original_name),{'name':graph.title},mask,
                          source_name=original_name.split('/')[-1],support_name=mask_name.split('/')[-1] if mask_name else None,
                          synthetic=graph.synthetic)
        rebound=decode_graph(archive.read('graph.bcg'),frame)
        tables=decode_tables(archive.read('atoms.csv'),archive.read('bonds.csv'),frame,graph.title)
        if [a.payload() for a in tables.atoms]!=[a.payload() for a in rebound.atoms] or [b.payload() for b in tables.bonds]!=[b.payload() for b in rebound.bonds]:
            raise InputError('The two readable tables disagree with the native source-bound graph.')
        actual=graph_inventory(frame,rebound)
        checks={'source_bound':actual['source_bound'],'same_graph_fingerprint':binding.get('graph_fingerprint')==graph.fingerprint(),
                'same_original_digest':binding.get('original_sha256')==graph.original_sha256}
        report=mapping(strict_packet_json(archive,'basic-structure-report.json'),'Structure report')
        computed={'formula':formula_for(graph),'valence':valence_report(graph),
                  'topology':topology_report(graph),'drawing':geometry_report(graph)}
        checks['same_basic_report']=json_text(report)==json_text(computed)
        if not all(checks.values()):
            raise InputError('Readable source graph claims do not reproduce against their original bytes.')
    return {'verified_source_graph':True,'checks':checks,'graph_fingerprint':graph.fingerprint(),
            'atom_count':len(graph.atoms),'bond_count':len(graph.bonds),'inventory_receipt':receipt,
            'scope':'Original bytes, explicit graph, two tables and basic reports agree. This does not establish that a manual chemical transcription is true.'}


def strict_packet_json(archive,name):
    from .graphio import strict_json
    return strict_json(archive.read(name))
