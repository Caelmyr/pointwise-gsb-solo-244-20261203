"""Local source image and editable graph workbench; no hidden chemistry service."""
from io import BytesIO
from pathlib import Path
from mimetypes import guess_type
import json,os,re
from flask import Flask,jsonify,request,send_file,make_response
from werkzeug.exceptions import RequestEntityTooLarge
from .diagrams import DiagramStore
from .store import MissingRecord,StaleRecord,BrokenEvidence
from .values import InputError,mapping,integer,value_range,boolean,text_value
from .model import Graph
from .frame import from_upload
from .demo import initialize
from .operations import TOOLS,compute,reproduce
from .geometry import pick
from .source_inspection import native_point
from .render import inspection_view,png_bytes,diagram_image,diagram_svg,source_overlay_svg,result_image
from . import wedgeproof
from .archive import create_exchange,verify_exchange,public_check
from .restore import create_restored_survey,receipt
from .intake import stage_capture_batch,commit_capture_batch,example_manifest

STATIC=Path(__file__).resolve().parent.parent/'static'


def payload():
    return mapping(request.get_json(silent=True),'JSON request')


def upload(name,required=False):
    item=request.files.get(name)
    if item is None or not item.filename:
        if required:
            raise InputError(f'Choose the {name} file.')
        return None
    return item


def download(data,mime,name):
    name=re.sub(r'[^a-zA-Z0-9_.-]+','-',name).strip('-')[:110] or 'paper-structure'
    return send_file(BytesIO(data),mimetype=mime,as_attachment=True,download_name=name)


def create_app(data_root=None):
    app=Flask(__name__,static_folder=str(STATIC),static_url_path='/assets')
    app.json.sort_keys=False
    app.config['MAX_CONTENT_LENGTH']=64*1024**2
    app.config['MAX_FORM_MEMORY_SIZE']=600*1024
    app.config['MAX_FORM_PARTS']=32
    store=DiagramStore(data_root or os.getenv('BONDCANVAS_DATA','data'))
    app.extensions['bondcanvas_store']=store

    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['Content-Security-Policy']="default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        if request.path.startswith('/api/'):
            response.headers['Cache-Control']='no-store'
        return response

    @app.errorhandler(InputError)
    def invalid(error):
        return jsonify(error=str(error)),400

    @app.errorhandler(MissingRecord)
    def missing(error):
        return jsonify(error=error.args[0]),404

    @app.errorhandler(StaleRecord)
    def stale(error):
        return jsonify(error=str(error)),409

    @app.errorhandler(BrokenEvidence)
    def broken(error):
        return jsonify(error=str(error)),422

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(error):
        return jsonify(error='The upload exceeds the documented transport limit.'),413

    @app.get('/')
    def index():
        return send_file(STATIC/'index.html')

    @app.get('/health')
    def health():
        return jsonify(status='ok',product='BondCanvas',schema=1)

    @app.get('/api/tools')
    def tools():
        return jsonify(tools={key:value.public() for key,value in TOOLS.items()})

    @app.post('/api/demo')
    def demo():
        return jsonify(workspace=initialize(store)),201

    @app.get('/api/workspaces')
    def workspaces():
        return jsonify(workspaces=store.workspaces())

    @app.post('/api/workspaces')
    def new_workspace():
        raw=payload()
        return jsonify(workspace=store.create_workspace(raw.get('title'),raw.get('location',''))),201

    @app.get('/api/workspaces/<key>')
    def workspace(key):
        return jsonify(workspace=store.find_workspace(key),captures=[h.public() for h in store.list_captures(key)],
                       diagrams=store.list_diagrams(key),results=store.list_results(key))

    @app.post('/api/workspaces/<key>/captures')
    def capture_upload(key):
        photo=upload('photo',True)
        support=upload('support')
        try:
            metadata=json.loads(request.form.get('metadata','{}'))
        except json.JSONDecodeError as error:
            raise InputError('Original image metadata must be JSON.') from error
        synthetic=boolean(metadata.get('synthetic',False),'Synthetic source declaration')
        frame=from_upload(photo,metadata,support,synthetic=synthetic)
        capture=store.add_capture(key,frame)
        return jsonify(capture=capture.public()),201

    @app.get('/api/captures/<key>/image')
    def capture_image(key):
        frame=store.load_frame(store.find_capture(key))
        return download(png_bytes(inspection_view(frame)),'image/png','original-preview.png')

    @app.get('/api/captures/<key>/original')
    def capture_original(key):
        handle=store.find_capture(key)
        name,data=store.original_media(handle,request.args.get('support')=='true')
        return download(data,guess_type(name)[0] or 'application/octet-stream',name)

    @app.get('/api/captures/<key>/point')
    def source_point(key):
        frame=store.load_frame(store.find_capture(key))
        x=value_range(request.args.get('x'),'Original x',0,frame.shape[1]-1)
        y=value_range(request.args.get('y'),'Original y',0,frame.shape[0]-1)
        return jsonify(native_point(frame,x,y,integer(request.args.get('radius',2),'Point radius',0,18)))

    @app.post('/api/workspaces/<key>/diagrams')
    def create_diagram(key):
        raw=payload()
        return jsonify(diagram=store.create_diagram(key,raw.get('capture_id'),raw.get('graph',{'title':'New manual drawing','atoms':[],'bonds':[]}))),201

    @app.get('/api/diagrams/<key>')
    def diagram(key):
        return jsonify(diagram=store.find_diagram(key))

    @app.put('/api/diagrams/<key>')
    def replace_diagram(key):
        raw=payload()
        return jsonify(diagram=store.replace_diagram(key,raw.get('graph'),raw.get('revision')))

    @app.post('/api/diagrams/<key>/edit')
    def edit_diagram(key):
        return jsonify(diagram=store.apply_edit(key,payload()))

    @app.post('/api/diagrams/<key>/clone')
    def clone_diagram(key):
        return jsonify(diagram=store.clone_diagram(key,payload().get('title'))),201

    @app.get('/api/diagrams/<key>/history')
    def graph_history(key):
        return jsonify(history=store.graph_history(key))

    @app.post('/api/diagrams/<key>/restore')
    def restore_graph_revision(key):
        raw=payload()
        return jsonify(diagram=store.restore_revision(key,raw.get('target_revision'),raw.get('revision')))

    @app.get('/api/diagrams/<key>/image')
    def graph_image(key):
        graph=store.load_graph(store.find_diagram(key))
        params={'atom_ids':request.args.get('ids')=='true','carbon_labels':request.args.get('carbon')=='true'}
        return download(png_bytes(diagram_image(graph,params)),'image/png','editable-structure.png')

    @app.get('/api/diagrams/<key>/svg')
    def graph_svg(key):
        graph=store.load_graph(store.find_diagram(key))
        return download(diagram_svg(graph,{'atom_ids':request.args.get('ids')=='true'}),'image/svg+xml','editable-structure.svg')

    @app.get('/api/diagrams/<key>/source-overlay')
    def graph_source_overlay(key):
        graph=store.load_graph(store.find_diagram(key))
        return download(source_overlay_svg(graph),'image/svg+xml','original-graph-anchors.svg')

    @app.get('/api/diagrams/<key>/pick')
    def drawing_pick(key):
        diagram=store.find_diagram(key)
        graph=store.load_graph(diagram)
        x=value_range(request.args.get('x'),'Editable drawing x',-2048,3072)
        y=value_range(request.args.get('y'),'Editable drawing y',-2048,3072)
        report=pick(graph,x,y)
        if report['kind']=='atom' and report['source'] is not None:
            frame=store.load_frame(store.find_capture(diagram['capture_id']))
            report['original_point']=native_point(frame,*report['source'],2)
        return jsonify(report)

    @app.get('/api/diagrams/<key>/download')
    def graph_download(key):
        diagram=store.find_diagram(key)
        return download(json.dumps(diagram['document'],ensure_ascii=False,indent=2).encode(),
                        'application/json','paper-structure.bcg')

    def operation_input(key,raw):
        diagram=store.find_diagram(key)
        params=store.snapshot_parameters(key,mapping(raw.get('params',{}),'Operation settings'))
        return diagram,compute(store,diagram['workspace_id'],raw.get('operation','overview'),[diagram['capture_id']],params)

    @app.post('/api/diagrams/<key>/measure')
    def graph_measure(key):
        raw=payload()
        diagram,values=operation_input(key,raw)
        handles,params,report,arrays=values
        return jsonify(report=report,params=params,layers=list(arrays))

    @app.post('/api/diagrams/<key>/results')
    def save_finding(key):
        raw=payload()
        diagram,values=operation_input(key,raw)
        handles,params,report,arrays=values
        result=store.create_result(diagram['workspace_id'],raw.get('operation','overview'),handles,params,report,arrays)
        return jsonify(result=result.public()),201

    @app.get('/api/results/<key>')
    def finding(key):
        result=store.find_result(key)
        store.verify_result_sources(result)
        return jsonify(result=result.public(),snapshot=store.source_diagram(result),receipt=receipt(store,result))

    @app.post('/api/results/<key>/reproduce')
    def replay(key):
        return jsonify(reproduce(store,store.find_result(key)))

    @app.get('/api/results/<key>/diagram')
    def saved_graph_image(key):
        snapshot=store.source_diagram(store.find_result(key))
        graph=Graph.read(snapshot['graph'])
        return download(png_bytes(diagram_image(graph)),'image/png','saved-structure.png')

    @app.post('/api/results/<key>/editable-copy')
    def editable_copy(key):
        result=store.find_result(key)
        snapshot=store.source_diagram(result)
        graph=dict(snapshot['graph'])
        graph['title']+=' restored copy'
        return jsonify(diagram=store.create_diagram(result.workspace_id,result.captures[0],graph)),201

    @app.get('/api/results/<key>/download')
    def finding_download(key):
        result=store.find_result(key)
        return download(json.dumps(result.public(),ensure_ascii=False,allow_nan=False,indent=2).encode(),
                        'application/json','source-linked-finding.json')

    @app.post('/api/workspaces/<key>/exchange')
    def exchange(key):
        raw=payload()
        result=create_exchange(store,store.find_workspace(key),raw.get('results',[]),boolean(raw.get('include_originals',True),'Include original images'))
        return download(result,'application/zip','paper-findings-exchange.zip')

    @app.post('/api/exchange-check')
    def exchange_check():
        return jsonify(public_check(verify_exchange(upload('archive',True))))

    @app.post('/api/exchange-restore')
    def restore_exchange():
        result=create_restored_survey(store,upload('archive',True).read(),request.form.get('title','Restored paper structures'))
        return jsonify(result),201

    @app.get('/api/intake-example')
    def intake_example():
        return jsonify(example_manifest())

    @app.post('/api/intake-check')
    def check_intake():
        return jsonify(stage_capture_batch(upload('archive',True)).report())

    @app.post('/api/workspaces/<key>/intake')
    def commit_intake(key):
        return jsonify(commit_capture_batch(store,key,stage_capture_batch(upload('archive',True)))),201

    @app.post('/api/labels/atom')
    def parse_typed_atom():
        from .labels import parse_atom_label
        return jsonify(parse_atom_label(payload().get('text')))

    @app.post('/api/labels/formula')
    def parse_typed_formula():
        from .labels import parse_formula
        return jsonify(parse_formula(payload().get('text')).payload())

    @app.get('/api/diagrams/<key>/atoms.csv')
    def atom_csv(key):
        from .graphio import encode_atoms
        return download(encode_atoms(store.load_graph(store.find_diagram(key))),'text/csv','structure-atoms.csv')

    @app.get('/api/diagrams/<key>/bonds.csv')
    def bond_csv(key):
        from .graphio import encode_bonds
        return download(encode_bonds(store.load_graph(store.find_diagram(key))),'text/csv','structure-bonds.csv')

    @app.get('/api/diagrams/<key>/mol')
    def mol_file(key):
        from .molfile import encode_mol
        return download(encode_mol(store.load_graph(store.find_diagram(key))),'chemical/x-mdl-molfile','structure.mol')

    @app.get('/api/diagrams/<key>/pdf')
    def diagram_pdf(key):
        from .paper_report import pdf_bytes
        diagram=store.find_diagram(key)
        frame=store.load_frame(store.find_capture(diagram['capture_id']))
        return download(pdf_bytes(frame,store.load_graph(diagram)),'application/pdf','source-graph-report.pdf')

    @app.get('/api/diagrams/<key>/source-cards')
    def atom_cards(key):
        from .paper_report import contact_sheet
        diagram=store.find_diagram(key)
        frame=store.load_frame(store.find_capture(diagram['capture_id']))
        return download(contact_sheet(frame,store.load_graph(diagram)),'image/png','original-atom-anchors.png')

    @app.get('/api/diagrams/<key>/inventory')
    def graph_source_inventory(key):
        from .inventory import graph_inventory
        diagram=store.find_diagram(key)
        frame=store.load_frame(store.find_capture(diagram['capture_id']))
        return jsonify(graph_inventory(frame,store.load_graph(diagram)))

    @app.get('/api/diagrams/<key>/audit')
    def audit_diagram(key):
        from .audit import document_audit
        diagram=store.find_diagram(key)
        frame=store.load_frame(store.find_capture(diagram['capture_id']))
        return jsonify(document_audit(frame,store.load_graph(diagram)))

    @app.get('/api/diagrams/<key>/drawing-metrics')
    def drawing_metrics(key):
        from .drawing_metrics import drawing_metrics
        return jsonify(drawing_metrics(store.load_graph(store.find_diagram(key))))

    @app.post('/api/diagrams/<key>/command')
    def drawing_command(key):
        from .editing import editor_command
        from .drawing_metrics import normalize_bond_scale
        raw=payload()
        previous=store.find_diagram(key)
        graph=store.load_graph(previous)
        if raw.get('command')=='normalize-bond-scale':
            graph,report=normalize_bond_scale(graph,raw.get('params',{}))
        else:
            graph,report=editor_command(graph,raw.get('command'),raw.get('params',{}))
        diagram=store.replace_diagram(key,graph.payload(),raw.get('revision'),raw.get('command'))
        return jsonify(diagram=diagram,command_report=report)

    @app.post('/api/diagrams/<key>/compare-revision')
    def compare_revision(key):
        from .differences import compare_revisions
        previous=store.find_diagram(key)
        target=integer(payload().get('other_revision'),'Compared graph revision',1,240)
        with store.connect() as connection:
            row=connection.execute('SELECT document FROM diagram_revision WHERE diagram_id=? AND revision=?',(key,target)).fetchone()
        if row is None:
            raise MissingRecord('The compared graph revision does not exist.')
        before=Graph.read(json.loads(row['document']))
        return jsonify(compare_revisions(before,store.load_graph(previous)))

    @app.get('/api/results/<key>/report.csv')
    def finding_csv(key):
        from .graphio import report_csv
        return download(report_csv(store.find_result(key).report),'text/csv','structure-report.csv')

    @app.post('/api/workspaces/<key>/import-graph')
    def import_graph_document(key):
        from .graphio import decode_graph
        capture=store.find_capture(request.form.get('capture_id'),key)
        graph=decode_graph(upload('graph',True),store.load_frame(capture))
        return jsonify(diagram=store.create_diagram(key,capture.id,graph.payload())),201

    @app.post('/api/workspaces/<key>/import-tables')
    def import_graph_tables(key):
        from .graphio import decode_tables
        capture=store.find_capture(request.form.get('capture_id'),key)
        graph=decode_tables(upload('atoms',True),upload('bonds',True),store.load_frame(capture),request.form.get('title','Imported graph tables'))
        return jsonify(diagram=store.create_diagram(key,capture.id,graph.payload())),201

    @app.post('/api/workspaces/<key>/import-mol')
    def import_molfile(key):
        from .molfile import decode_mol
        capture=store.find_capture(request.form.get('capture_id'),key)
        graph,report=decode_mol(upload('mol',True),store.load_frame(capture))
        return jsonify(diagram=store.create_diagram(key,capture.id,graph.payload()),import_report=report),201

    @app.get('/api/workspaces/<key>/structure-library')
    def structure_library(key):
        from .library import list_structures
        return jsonify(list_structures(store,key,dict(request.args)))

    @app.get('/api/workspaces/<key>/structure-summary')
    def structure_summary(key):
        from .library import workspace_summary
        return jsonify(workspace_summary(store,key))

    @app.post('/api/workspaces/<key>/query-library')
    def query_library(key):
        from .library import search_literal_library
        raw=payload()
        graph=Graph.read(raw.get('query_graph'))
        return jsonify(search_literal_library(store,key,graph,raw.get('params',{})))

    @app.post('/api/workspaces/<key>/editable-package')
    def export_editable_project(key):
        from .project_archive import export_project
        return download(export_project(store,key,payload().get('diagrams')),'application/zip','editable-paper-graphs.zip')

    @app.post('/api/editable-package/check')
    def check_editable_project():
        from .project_archive import inspect_project
        return jsonify(inspect_project(upload('archive',True)).report())

    @app.post('/api/editable-package/restore')
    def restore_editable_project():
        from .project_archive import import_project
        return jsonify(import_project(store,upload('archive',True),request.form.get('title'))),201

    @app.get('/api/diagrams/<key>/source-package')
    def source_package(key):
        from .source_package import complete_source_packet
        diagram=store.find_diagram(key)
        frame=store.load_frame(store.find_capture(diagram['capture_id'],diagram['workspace_id']))
        return download(complete_source_packet(frame,store.load_graph(diagram)),'application/zip','readable-source-graph.zip')

    @app.post('/api/diagrams/<key>/native-detail')
    def native_detail_packet(key):
        from .source_package import native_detail
        diagram=store.find_diagram(key)
        frame=store.load_frame(store.find_capture(diagram['capture_id'],diagram['workspace_id']))
        return download(native_detail(frame,store.load_graph(diagram),payload()),'application/zip','original-pixel-detail.zip')

    @app.post('/api/readable-packet/check')
    def check_readable_packet():
        from .source_package import inspect_readable_packet
        return jsonify(inspect_readable_packet(upload('archive',True)))

    @app.post('/api/diagrams/<key>/transaction-preview')
    def preview_manual_transaction(key):
        from .transactions import preview_transaction
        return jsonify(preview_transaction(store,key,payload()))

    @app.post('/api/diagrams/<key>/transaction')
    def commit_manual_transaction(key):
        from .transactions import commit_transaction
        raw=payload()
        return jsonify(commit_transaction(store,key,raw.get('edits'),raw.get('revision')))

    @app.post('/api/readable-packet/verify-graph')
    def verify_readable_graph():
        from .source_package import verify_structure_packet
        return jsonify(verify_structure_packet(upload('archive',True)))

    @app.get('/api/diagrams/<key>/revision-integrity')
    def revision_integrity(key):
        from .revision_integrity import inspect_revisions
        return jsonify(inspect_revisions(store,key))

    @app.post('/api/diagrams/<key>/select-marks')
    def select_explicit_marks(key):
        from .selection import select_marks
        return jsonify(select_marks(store.load_graph(store.find_diagram(key)),payload()))

    @app.post('/api/diagrams/<key>/pixel-distances')
    def measure_explicit_distances(key):
        from .selection import selection_distances
        return jsonify(selection_distances(store.load_graph(store.find_diagram(key)),payload()))

    @app.post('/api/diagrams/<key>/expand-selection')
    def expand_manual_selection(key):
        from .selection import expand_selection
        return jsonify(expand_selection(store.load_graph(store.find_diagram(key)),payload()))

    # ------------------------------------------------------------------
    # Wedge bond proofing workbench (楔键校样): open pack / plan master /
    # size checks / stereo readback / return-paper cue reading & registry.
    # ------------------------------------------------------------------
    wp_ledger = wedgeproof.WedgeLedger(store.root)
    app.extensions['wedge_ledger'] = wp_ledger
    app.extensions['wedge_packs'] = {}

    def wp_pack(raw=None):
        cache = app.extensions['wedge_packs']
        upload = request.files.get('pack')
        if upload is not None and upload.filename:
            pack = wedgeproof.open_pack_zip(upload.read(), wp_ledger.root)
            cache[pack.pack_id()] = pack
            wp_ledger.save_pack(pack)
            return pack
        if raw is None:
            raw = payload()
        pack_id = raw.get('pack_id')
        if pack_id and pack_id in cache:
            return cache[pack_id]
        elif raw.get('source') == 'practice' or (not raw.get('path') and not pack_id):
            directory = wedgeproof.default_pack_dir()
            if directory is None:
                raise InputError('No practice pack found; upload a same-format pack ZIP or pass path.')
            pack = wedgeproof.open_pack_directory(directory)
        elif raw.get('path'):
            pack = wedgeproof.open_pack_directory(raw['path'])
        elif pack_id:
            record = wp_ledger._read_index()
            entry = next((p for p in record['packs'] if p['id'] == pack_id), None)
            if entry is None:
                raise MissingRecord('The wedge proof pack is not opened in this data root.')
            pack = wedgeproof.open_pack_directory(entry['directory'])
        else:
            raise InputError('Choose a practice pack, a pack path or an uploaded ZIP.')
        cache[pack.pack_id()] = pack
        wp_ledger.save_pack(pack)
        return pack

    @app.post('/api/wedge-proof/open-pack')
    def wp_open_pack():
        pack = wp_pack()
        return jsonify(pack=pack.summary(),
                       centers={c: wedgeproof.center_incident_bonds(pack.plate_graph, c)
                                for c in pack.identity})

    @app.post('/api/wedge-proof/candidates')
    def wp_candidates():
        pack = wp_pack()
        rows = wedgeproof.enumerate_candidates(pack)
        chosen = wedgeproof.choose_master(pack, rows)
        compact = [{k: v for k, v in row.items() if k != 'report'} for row in rows]
        return jsonify(pack_id=pack.pack_id(), candidates=compact,
                       recommended_id=chosen['assignment_key'],
                       tradeoff=chosen.get('tradeoff'),
                       recommended_report=chosen['report'])

    @app.post('/api/wedge-proof/evaluate')
    def wp_evaluate():
        raw = payload()
        pack = wp_pack(raw)
        report = wedgeproof.evaluate_assignment(pack, raw.get('assignments', []))
        return jsonify(report=report)

    @app.get('/api/wedge-proof/sheet')
    def wp_sheet():
        pack = wp_pack(request.args)
        assignments = json.loads(request.args.get('assignment', '[]'))
        scale = float(request.args.get('scale', '1'))
        evaluation = wedgeproof.evaluate_assignment(pack, assignments)
        graph = wedgeproof.apply_assignments(pack.plate_graph, assignments)
        data = wedgeproof.render_master_sheet(graph, evaluation, scale=scale,
                                              annotate=request.args.get('annotate', 'true') != 'false')
        return send_file(BytesIO(data), mimetype='image/png',
                         download_name=f'wedge-proof-sheet-{scale:g}x.png')

    def wp_ensure_bondcanvas_master(pack, evaluation):
        """Mirror the chosen master into the ordinary BondCanvas store and save
        an immutable wedge-proof finding that the standard replay can reopen."""
        workspaces = store.workspaces()
        title = f"Wedge proof master · {pack.plate_capture} · plate stereo"
        ws = next((w for w in workspaces if w['title'] == title), None)
        if ws is None:
            ws = store.create_workspace(title, 'Wedge bond proofing workbench')
        captures = store.list_captures(ws['id'])
        capture = next((c for c in captures if c.measurement.name == pack.plate_capture), None)
        media = pack.media[pack.plate_capture]
        if capture is None:
            photo_data = media.photo_path.read_bytes()
            support_data = media.support_path.read_bytes() if media.support_path else None
            frame = wedgeproof_frame_upload(photo_data, support_data, pack.plate_capture)
            capture = store.add_capture(ws['id'], frame)
        graph_payload = dict(evaluation['graph'])
        graph_payload['title'] = f"Wedge master {pack.plate_capture} · {evaluation['assignment_key'][:48]}"
        diagrams = store.list_diagrams(ws['id'])
        diagram = next((d for d in diagrams if d['capture_id'] == capture.id
                       and d['document'].get('title') == graph_payload['title']), None)
        if diagram is None:
            diagram = store.create_diagram(ws['id'], capture.id, graph_payload)
        params = {'graph': diagram['document'], 'wedge_card': pack.card,
                  'wedge_assignment': evaluation['assignment']}
        handles, frozen_params, report, arrays = compute(
            store, ws['id'], 'wedge-proof', [capture.id], params)
        result = store.create_result(ws['id'], 'wedge-proof', handles, frozen_params, report, arrays)
        return ws['id'], capture.id, diagram['id'], result.id

    def wedgeproof_frame_upload(photo_data, support_data, name):
        from .frame import from_upload
        photo = BytesIO(photo_data)
        support = BytesIO(support_data) if support_data else None
        metadata = {'name': name, 'synthetic': True, 'specimen_kind': 'structure',
                    'orientation': 'upright', 'light_mode': 'reflected',
                    'notes': 'Procedural teaching wedge-proof pack original.'}
        return from_upload(photo, metadata, support, source_name=f'{name}.png',
                           support_name=f'{name}-support.png' if support_data else None,
                           synthetic=True)

    @app.post('/api/wedge-proof/save-master')
    def wp_save_master():
        raw = payload()
        pack = wp_pack(raw)
        evaluation = wedgeproof.evaluate_assignment(pack, raw.get('assignments', []))
        if not evaluation['decision']['usable'] and not raw.get('force'):
            return jsonify(error='The assignment fails identity or separation gates; inspect the report '
                                 'or pass force=true to save the trade-off anyway.',
                           report=evaluation), 400
        tradeoff = raw.get('tradeoff')
        ws_id, capture_id, diagram_id, finding_id = wp_ensure_bondcanvas_master(pack, evaluation)
        sheets = {
            'full': wedgeproof.render_master_sheet(
                wedgeproof.apply_assignments(pack.plate_graph, evaluation['assignment']),
                evaluation, scale=1.0, annotate=True),
            'half': wedgeproof.render_master_sheet(
                wedgeproof.apply_assignments(pack.plate_graph, evaluation['assignment']),
                evaluation, scale=0.5, annotate=True),
        }
        record = wp_ledger.save_master(evaluation, tradeoff=tradeoff, finding_id=finding_id,
                                       diagram_id=diagram_id, workspace_id=ws_id, sheet_bytes=sheets)
        return jsonify(master=record, finding_id=finding_id, workspace_id=ws_id,
                       diagram_id=diagram_id), 201

    @app.post('/api/wedge-proof/returns/analyze')
    def wp_return_analyze():
        raw = payload()
        pack = wp_pack(raw)
        capture_name = raw.get('capture')
        if capture_name not in pack.media:
            raise InputError(f'Unknown return capture {capture_name!r}.')
        return_read = wedgeproof.read_return_cue(pack, capture_name, overrides=raw.get('overrides'))
        master_combo = raw.get('master_combo')
        master_id = raw.get('master_id')
        if master_combo is None and master_id:
            master = wp_ledger.get_master(master_id)
            master_combo = master['stereo_readback_combo']
        if master_combo is None:
            index = wp_ledger._read_index()
            saved = index['masters'][-1]['id'] if index.get('masters') else None
            if saved:
                master_combo = wp_ledger.get_master(saved)['stereo_readback_combo']
            else:
                chosen = wedgeproof.choose_master(pack)
                master_combo = chosen['stereo_combo']
        comparison = wedgeproof.compare_return_to_master(return_read, master_combo, pack.identity)
        return jsonify(return_read=return_read, comparison=comparison, master_combo=master_combo)

    @app.post('/api/wedge-proof/returns/cue-sheet')
    def wp_return_cue_sheet():
        raw = payload()
        pack = wp_pack(raw)
        return_read = wedgeproof.read_return_cue(pack, raw.get('capture'), overrides=raw.get('overrides'))
        data = wedgeproof.render_cue_sheet(pack, return_read)
        return send_file(BytesIO(data), mimetype='image/png',
                         download_name=f'{return_read["capture"]}-cue-sheet.png')

    @app.post('/api/wedge-proof/returns/save')
    def wp_return_save():
        raw = payload()
        pack = wp_pack(raw)
        capture_name = raw.get('capture')
        return_read = wedgeproof.read_return_cue(pack, capture_name, overrides=raw.get('overrides'))
        master_combo = raw.get('master_combo')
        master_id = raw.get('master_id')
        if master_combo is None and master_id:
            master_combo = wp_ledger.get_master(master_id)['stereo_readback_combo']
        if master_combo is None:
            index = wp_ledger._read_index()
            saved = index['masters'][-1]['id'] if index.get('masters') else None
            master_combo = wp_ledger.get_master(saved)['stereo_readback_combo'] if saved \
                else wedgeproof.choose_master(pack)['stereo_combo']
        comparison = wedgeproof.compare_return_to_master(return_read, master_combo, pack.identity)
        cue_png = wedgeproof.render_cue_sheet(pack, return_read)
        record = wp_ledger.save_return(return_read, comparison, master_id=master_id, cue_sheet=cue_png,
                                        recompute_inputs={'overrides': raw.get('overrides'),
                                                          'master_combo': master_combo})
        return jsonify(return_record=record, comparison=comparison), 201

    @app.post('/api/wedge-proof/returns/<return_id>/recompute')
    def wp_return_recompute(return_id):
        raw = payload()
        record = wp_ledger.get_return(return_id)
        if record is None:
            raise MissingRecord('The wedge return record does not exist.')
        pack = wp_pack({'pack_id': record['pack_id']})
        return_read = wedgeproof.read_return_cue(pack, record['capture'], overrides=raw.get('overrides'))
        master_id = raw.get('master_id') or record.get('master_id')
        master_combo = raw.get('master_combo')
        if master_combo is None and master_id:
            master_combo = wp_ledger.get_master(master_id)['stereo_readback_combo']
        if master_combo is None and record.get('comparison', {}).get('per_center'):
            master_combo = [record['comparison']['per_center'][c]['master_config'] for c in pack.identity]
        if master_combo is None:
            master_combo = wedgeproof.choose_master(pack)['stereo_combo']
        comparison = wedgeproof.compare_return_to_master(return_read, master_combo, pack.identity)
        updated = wp_ledger.append_return_recompute(
            return_id, return_read, comparison,
            {'overrides': raw.get('overrides'), 'master_combo': master_combo})
        return jsonify(return_record=updated, comparison=comparison)

    @app.get('/api/wedge-proof/records')
    def wp_records():
        return jsonify(ledger=wp_ledger.list_records())

    @app.get('/api/wedge-proof/masters/<master_id>')
    def wp_master(master_id):
        return jsonify(master=wp_ledger.get_master(master_id))

    @app.get('/api/wedge-proof/returns/<return_id>')
    def wp_return_record(return_id):
        record = wp_ledger.get_return(return_id)
        if record is None:
            raise MissingRecord('The wedge return record does not exist.')
        return jsonify(return_record=record)

    @app.get('/api/wedge-proof/sheet-file')
    def wp_sheet_file():
        relative = request.args.get('path', '')
        return send_file(wp_ledger.sheet_path(relative), mimetype='image/png')

    return app


def main():
    create_app().run(host='0.0.0.0',port=int(os.getenv('PORT','8080')),threaded=True)


if __name__=='__main__':
    main()
