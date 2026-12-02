"""Editable graph revisions bind one original; findings stay immutable."""
from contextlib import closing
from hashlib import sha256
from uuid import uuid4
import json
from .store import WorkspaceStore,MissingRecord,StaleRecord,BrokenEvidence,json_text
from .model import Graph,DOC_SCHEMA,Atom,Bond,plain_data,identity
from .values import InputError,record_id,text_value,mapping,sequence,integer,now_iso

TABLES='''
CREATE TABLE IF NOT EXISTS diagram(
 id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspace(id),
 capture_id TEXT NOT NULL REFERENCES capture(id), title TEXT NOT NULL,
 document TEXT NOT NULL, revision INTEGER NOT NULL, fingerprint TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS diagrams_by_workspace ON diagram(workspace_id);
CREATE TABLE IF NOT EXISTS diagram_revision(
 diagram_id TEXT NOT NULL REFERENCES diagram(id), revision INTEGER NOT NULL,
 document TEXT NOT NULL, fingerprint TEXT NOT NULL, operation TEXT NOT NULL,
 recorded_at TEXT NOT NULL, PRIMARY KEY(diagram_id,revision)
);
'''
MAX_DIAGRAMS=40
MAX_REVISIONS=240


class DiagramStore(WorkspaceStore):
    def __init__(self,root):
        super().__init__(root)
        with self.transaction() as conn:
            conn.executescript(TABLES)

    def _public_diagram(self,row):
        return {'id':row['id'],'workspace_id':row['workspace_id'],'capture_id':row['capture_id'],
                'title':row['title'],'document':json.loads(row['document']),'revision':row['revision'],
                'fingerprint':row['fingerprint'],'created_at':row['created_at'],'updated_at':row['updated_at']}

    def list_diagrams(self,workspace_id):
        self.find_workspace(workspace_id)
        with closing(self.connect()) as conn:
            rows=conn.execute('SELECT * FROM diagram WHERE workspace_id=? ORDER BY created_at,id',(workspace_id,)).fetchall()
        return [self._public_diagram(row) for row in rows]

    def find_diagram(self,diagram_id):
        key=record_id(diagram_id,'diagram')
        with closing(self.connect()) as conn:
            row=conn.execute('SELECT * FROM diagram WHERE id=?',(key,)).fetchone()
        if row is None:
            raise MissingRecord('This editable drawing no longer exists.')
        result=self._public_diagram(row)
        graph=self.load_graph(result)
        if graph.fingerprint()!=result['fingerprint']:
            raise BrokenEvidence('Stored graph document differs from its recorded fingerprint.')
        return result

    def load_graph(self,diagram):
        capture=self.find_capture(diagram['capture_id'],diagram['workspace_id'])
        frame=self.load_frame(capture)
        return Graph.read(diagram['document'],frame)

    def create_diagram(self,workspace_id,capture_id,raw):
        capture=self.find_capture(capture_id,workspace_id)
        frame=self.load_frame(capture)
        graph=Graph.read(raw,frame)
        stamp=now_iso()
        key=uuid4().hex
        document=plain_data(graph.payload())
        fingerprint=graph.fingerprint()
        with self.transaction() as conn:
            count=conn.execute('SELECT count(*) FROM diagram WHERE workspace_id=?',(workspace_id,)).fetchone()[0]
            if count>=MAX_DIAGRAMS:
                raise InputError('This workspace has reached its editable graph limit.')
            conn.execute('INSERT INTO diagram VALUES (?,?,?,?,?,?,?,?,?)',
                         (key,workspace_id,capture_id,graph.title,document,1,fingerprint,stamp,stamp))
            conn.execute('INSERT INTO diagram_revision VALUES (?,?,?,?,?,?)',
                         (key,1,document,fingerprint,'create',stamp))
        return self.find_diagram(key)

    def replace_diagram(self,diagram_id,raw,expected,operation='replace'):
        previous=self.find_diagram(diagram_id)
        frame=self.load_frame(self.find_capture(previous['capture_id'],previous['workspace_id']))
        graph=Graph.read(raw,frame)
        revision=integer(expected,'Expected graph revision',1,MAX_REVISIONS)
        if revision!=previous['revision']:
            raise StaleRecord('This graph was edited in another window. Reload its current revision.')
        if revision>=MAX_REVISIONS:
            raise InputError('This drawing has reached its revision limit; create a separate copy.')
        document=plain_data(graph.payload())
        fingerprint=graph.fingerprint()
        stamp=now_iso()
        label=text_value(operation,'Graph operation label',80)
        with self.transaction() as conn:
            cursor=conn.execute('UPDATE diagram SET title=?,document=?,revision=revision+1,fingerprint=?,updated_at=? WHERE id=? AND revision=?',
                                (graph.title,document,fingerprint,stamp,diagram_id,revision))
            if cursor.rowcount!=1:
                raise StaleRecord('The graph changed while this edit was being committed.')
            conn.execute('INSERT INTO diagram_revision VALUES (?,?,?,?,?,?)',
                         (diagram_id,revision+1,document,fingerprint,label,stamp))
        return self.find_diagram(diagram_id)

    def graph_history(self,diagram_id):
        self.find_diagram(diagram_id)
        with closing(self.connect()) as conn:
            rows=conn.execute('SELECT revision,fingerprint,operation,recorded_at FROM diagram_revision WHERE diagram_id=? ORDER BY revision',
                              (diagram_id,)).fetchall()
        return [dict(row) for row in rows]

    def restore_revision(self,diagram_id,target_revision,expected):
        self.find_diagram(diagram_id)
        target=integer(target_revision,'Restored graph revision',1,MAX_REVISIONS)
        with closing(self.connect()) as conn:
            row=conn.execute('SELECT document FROM diagram_revision WHERE diagram_id=? AND revision=?',(diagram_id,target)).fetchone()
        if row is None:
            raise MissingRecord('The requested graph revision does not exist.')
        return self.replace_diagram(diagram_id,json.loads(row['document']),expected,f'restore revision {target}')

    def apply_edit(self,diagram_id,raw):
        p=mapping(raw,'Graph edit')
        previous=self.find_diagram(diagram_id)
        expected=p.get('revision')
        graph=self.load_graph(previous)
        kind=p.get('operation')
        if kind=='move-atoms':
            positions=mapping(p.get('positions'),'New atom positions')
            updated=graph.with_positions(positions)
        elif kind=='put-atom':
            payload=graph.payload()
            new=Atom.read(p.get('atom'),graph.shape)
            found=any(a.id==new.id for a in graph.atoms)
            payload['atoms']=[new.payload() if a.id==new.id else a.payload() for a in graph.atoms]
            if not found:
                payload['atoms'].append(new.payload())
            updated=Graph.read(payload)
        elif kind=='put-bond':
            payload=graph.payload()
            new=Bond.read(p.get('bond'),set(graph.atom_map()),graph.shape)
            found=any(b.id==new.id for b in graph.bonds)
            payload['bonds']=[new.payload() if b.id==new.id else b.payload() for b in graph.bonds]
            if not found:
                payload['bonds'].append(new.payload())
            updated=Graph.read(payload)
        elif kind=='delete-atom':
            key=identity(p.get('atom_id'),'Deleted atom')
            if key not in graph.atom_map():
                raise InputError('The deleted atom is not part of this drawing.')
            payload=graph.payload()
            payload['atoms']=[a.payload() for a in graph.atoms if a.id!=key]
            payload['bonds']=[b.payload() for b in graph.bonds if key not in (b.a,b.b)]
            updated=Graph.read(payload)
        elif kind=='delete-bond':
            key=identity(p.get('bond_id'),'Deleted bond')
            if key not in graph.bond_map():
                raise InputError('The deleted bond is not part of this drawing.')
            payload=graph.payload()
            payload['bonds']=[b.payload() for b in graph.bonds if b.id!=key]
            updated=Graph.read(payload)
        elif kind=='transform':
            from .geometry import transform
            updated,detail=transform(graph,p.get('params',{}))
        elif kind=='rename':
            payload=graph.payload()
            payload['title']=p.get('title')
            updated=Graph.read(payload)
        else:
            raise InputError('Choose move-atoms, put-atom, put-bond, delete-atom, delete-bond, transform or rename.')
        return self.replace_diagram(diagram_id,updated.payload(),expected,kind)

    def clone_diagram(self,diagram_id,title=None):
        original=self.find_diagram(diagram_id)
        graph=self.load_graph(original)
        raw=graph.payload()
        raw['title']=text_value(title or graph.title+' copy','Copied drawing title',120)
        return self.create_diagram(original['workspace_id'],original['capture_id'],raw)

    def snapshot_parameters(self,diagram_id,extras=None):
        diagram=self.find_diagram(diagram_id)
        return {'graph':diagram['document'],'graph_document_id':diagram_id,
                'graph_revision':diagram['revision'],'graph_fingerprint':diagram['fingerprint'],
                **(extras or {})}

    def source_diagram(self,result):
        raw=result.params.get('graph')
        if raw is None:
            return None
        handles=self.verify_result_sources(result)
        frame=self.load_frame(handles[0])
        graph=Graph.read(raw,frame)
        return {'source_capture':handles[0].id,'graph':graph.payload(),'graph_fingerprint':graph.fingerprint(),
                'editable_document_id_at_capture':result.params.get('graph_document_id'),
                'editable_revision_at_capture':result.params.get('graph_revision'),
                'note':'Saved graph is independent of later edits; source media and exact old graph are retained.'}
