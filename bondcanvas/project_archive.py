"""Checked current editable drawings with untouched original paper media."""
from dataclasses import dataclass
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile,ZIP_DEFLATED,BadZipFile
from .archive import _flat_inventory,_verified_members,OUTPUT_MAX
from .graphio import strict_json,encode_graph,decode_graph
from .frame import from_upload
from .model import Graph,plain_data
from .store import hash_data,json_text
from .values import InputError,mapping,sequence,record_id,text_value,boolean,now_iso

SCHEMA='bondcanvas-editable-project-1'


@dataclass(frozen=True)
class PreparedProject:
    title:str
    source_workspace:str
    checksum:str
    frames:dict
    graphs:tuple
    inventory:tuple

    def report(self):
        return {'verified':True,'title':self.title,'source_workspace':self.source_workspace,'checksum':self.checksum,
                'originals':[{'old_capture_id':key,'name':frame.metadata.name,'original_sha256':frame.metadata.original_sha256,
                              'shape':list(frame.shape),'has_independent_support':frame.support_original is not None}
                             for key,frame in self.frames.items()],
                'graphs':[{'old_diagram_id':row['id'],'title':graph.title,'atom_count':len(graph.atoms),
                           'bond_count':len(graph.bonds),'capture_id':row['capture_id'],'fingerprint':graph.fingerprint()}
                          for row,graph in self.graphs],
                'files':list(self.inventory),'scope':'Current editable graph snapshots and original bytes only; not old revision history or an approval certificate.'}


def export_project(store,workspace_id,diagram_ids):
    workspace=store.find_workspace(workspace_id)
    ids=sequence(diagram_ids,'Editable drawings to package',1,12)
    if len(set(ids))!=len(ids):
        raise InputError('Choose every editable drawing once.')
    documents=[]
    captures={}
    files={'survey.json':json_text(workspace).encode()}
    for key in ids:
        diagram=store.find_diagram(key)
        if diagram['workspace_id']!=workspace_id:
            raise InputError('A selected editable drawing belongs to another workspace.')
        graph=store.load_graph(diagram)
        handle=store.find_capture(diagram['capture_id'],workspace_id)
        captures[handle.id]=handle
        path='result/'+diagram['id']+'.json'
        files[path]=encode_graph(graph)
        documents.append({'id':diagram['id'],'capture_id':handle.id,'path':path,'fingerprint':graph.fingerprint(),
                          'source_revision':diagram['revision'],'title':graph.title})
    origins=[]
    for key,handle in captures.items():
        name,data=store.original_media(handle)
        media_path='capture/'+key+'/media.bin'
        files[media_path]=data
        mask_path=None
        if handle.measurement.support_sha256:
            support_name,support=store.original_media(handle,True)
            mask_path='capture/'+key+'/mask.bin'
            files[mask_path]=support
        origins.append({'id':key,'metadata':handle.measurement.payload(),'photo_path':media_path,'support_path':mask_path,
                        'width':handle.width,'height':handle.height,'source_frame_hash':handle.frame_hash})
    manifest={'schema':SCHEMA,'workspace_id':workspace_id,'survey_path':'survey.json','captures':origins,
              'diagrams':documents,'files':[{'path':name,'sha256':hash_data(data),'size':len(data)} for name,data in files.items()],
              'scope':'Current editable graph snapshots. Original media retained; no claim of automatic OCR or inferred chemistry.'}
    stream=BytesIO()
    with ZipFile(stream,'w',compression=ZIP_DEFLATED) as writer:
        writer.writestr('manifest.json',json_text(manifest).encode())
        for name,data in files.items():
            writer.writestr(name,data)
    data=stream.getvalue()
    if len(data)>OUTPUT_MAX:
        raise InputError('The editable graph package exceeds its sixty-megabyte limit.')
    return data


def package_bytes(source):
    data=source.read(OUTPUT_MAX+1) if hasattr(source,'read') else source
    if not isinstance(data,bytes) or not 1<=len(data)<=OUTPUT_MAX:
        raise InputError('Choose a nonempty editable graph ZIP of at most sixty megabytes.')
    return data


def inspect_project(source):
    raw=package_bytes(source)
    try:
        with ZipFile(BytesIO(raw)) as book:
            members=_flat_inventory(book)
            manifest=mapping(strict_json(book.read(members['manifest.json'])),'Editable graph manifest')
            if manifest.get('schema')!=SCHEMA:
                raise InputError('This ZIP is not a BondCanvas editable-project package.')
            checked,contents=_verified_members(book,manifest,members)
    except (BadZipFile,RuntimeError,KeyError,OSError) as error:
        raise InputError('The editable graph ZIP cannot be read completely.') from error
    workspace_id=record_id(manifest.get('workspace_id'),'Source workspace')
    if manifest.get('survey_path')!='survey.json' or 'survey.json' not in contents:
        raise InputError('The editable graph package lacks its declared source workspace.')
    workspace=mapping(strict_json(contents['survey.json']),'Source workspace metadata')
    if workspace.get('id')!=workspace_id:
        raise InputError('The editable project workspace ID disagrees with its manifest.')
    title=text_value(workspace.get('title'),'Source workspace title',100)
    captures=sequence(manifest.get('captures'),'Editable project originals',1,12)
    frames={}
    consumed={'survey.json'}
    for row in captures:
        p=mapping(row,'Editable project original')
        key=record_id(p.get('id'),'Source capture')
        if key in frames:
            raise InputError('The editable project repeats an original capture ID.')
        media='capture/'+key+'/media.bin'
        mask='capture/'+key+'/mask.bin' if p.get('support_path') is not None else None
        if p.get('photo_path')!=media or media not in contents:
            raise InputError('An editable project original has no declared photo bytes.')
        if mask and (p.get('support_path')!=mask or mask not in contents):
            raise InputError('An editable project original has no declared support bytes.')
        metadata=mapping(p.get('metadata'),'Original drawing metadata')
        declared=metadata.get('original_sha256')
        if declared!=hash_data(contents[media]):
            raise InputError('An original drawing does not match its metadata digest.')
        expected_mask=hash_data(contents[mask]) if mask else None
        if metadata.get('support_sha256')!=expected_mask:
            raise InputError('An original support does not match its metadata digest.')
        synthetic=boolean(metadata.get('synthetic',False),'Synthetic source declaration')
        frame=from_upload(contents[media],metadata,contents[mask] if mask else None,
                          source_name=metadata.get('original_name'),support_name=metadata.get('support_name'),synthetic=synthetic)
        if frame.shape!=(p.get('height'),p.get('width')):
            raise InputError('The decoded original dimensions differ from the package metadata.')
        frames[key]=frame
        consumed.add(media)
        if mask:
            consumed.add(mask)
    rows=sequence(manifest.get('diagrams'),'Editable graph documents',1,12)
    graphs=[]
    seen=set()
    used_captures=set()
    for raw_row in rows:
        row=mapping(raw_row,'Editable graph document')
        key=record_id(row.get('id'),'Source diagram')
        if key in seen:
            raise InputError('The editable project repeats a diagram ID.')
        seen.add(key)
        capture_id=record_id(row.get('capture_id'),'Graph original')
        if capture_id not in frames:
            raise InputError('A graph document refers to a missing original.')
        path='result/'+key+'.json'
        if row.get('path')!=path or path not in contents:
            raise InputError('The editable project lacks a declared graph JSON.')
        graph=decode_graph(contents[path],frames[capture_id])
        if row.get('fingerprint')!=graph.fingerprint():
            raise InputError('A graph fingerprint disagrees with its parsed source-anchored document.')
        if row.get('title')!=graph.title:
            raise InputError('A graph title disagrees with its manifest.')
        graphs.append((row,graph))
        used_captures.add(capture_id)
        consumed.add(path)
    if used_captures!=set(frames) or consumed!=set(contents):
        raise InputError('The editable package has orphaned or unreferenced media/documents.')
    return PreparedProject(title,workspace_id,hash_data(raw),frames,tuple(graphs),tuple(checked))


def import_project(store,source,title=None):
    prepared=inspect_project(source)
    name=text_value(title or prepared.title+' received','Restored editable workspace title',100)
    target=uuid4().hex
    stamp=now_iso()
    captures={key:store._capture_fields(target,frame) for key,frame in prepared.frames.items()}
    documents=[]
    history=[]
    origins=[]
    for old,graph in prepared.graphs:
        key=uuid4().hex
        capture_id=captures[old['capture_id']][0]
        document=plain_data(graph.payload())
        fingerprint=graph.fingerprint()
        documents.append((key,target,capture_id,graph.title,document,1,fingerprint,stamp,stamp))
        history.append((key,1,document,fingerprint,'checked editable-project import',stamp))
        origins.append({'source_diagram':old['id'],'new_diagram':key,'source_revision':old.get('source_revision'),
                        'source_graph_fingerprint':fingerprint})
    with store.transaction() as db:
        store._create_workspace(db,target,name,'Received current paper graph snapshots',stamp)
        db.executemany('INSERT INTO capture VALUES (?,?,?,?,?,?,?,?,?)',list(captures.values()))
        db.executemany('INSERT INTO diagram VALUES (?,?,?,?,?,?,?,?,?)',documents)
        db.executemany('INSERT INTO diagram_revision VALUES (?,?,?,?,?,?)',history)
    return {'workspace':store.find_workspace(target),'originals':len(captures),'diagrams':len(documents),
            'origins':origins,'checksum':prepared.checksum,'history_imported':False,
            'note':'Restored as separate editable identities. The source workspace and saved findings are untouched.'}
