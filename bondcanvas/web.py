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

    return app


def main():
    create_app().run(host='0.0.0.0',port=int(os.getenv('PORT','8080')),threaded=True)


if __name__=='__main__':
    main()
