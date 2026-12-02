"""Native graph JSON and explicit two-table atom/bond CSV transport."""
from io import StringIO,BytesIO
from collections import Counter
import csv,json
from .model import Graph,DOC_SCHEMA,plain_data
from .values import InputError,mapping,text_value

MAX_DOCUMENT=768*1024
ATOM_COLUMNS=('id','element','charge','isotope','attached_h','drawing_x','drawing_y','source_x','source_y','label','role','source_box_json','note')
BOND_COLUMNS=('id','a','b','order','style','source_path_json','note')


def read_bytes(source,limit=MAX_DOCUMENT):
    data=source.read(limit+1) if hasattr(source,'read') else source
    if isinstance(data,str):
        data=data.encode('utf-8')
    if not isinstance(data,bytes) or not data or len(data)>limit:
        raise InputError('Choose a nonempty graph document within its supported byte limit.')
    return data


def strict_json(source):
    data=read_bytes(source)
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:
                raise InputError('A graph JSON object repeats a field name.')
            result[key]=value
        return result
    def constant(value):
        raise InputError('Graph JSON cannot contain nonfinite constants.')
    try:
        return json.loads(data.decode('utf-8-sig'),object_pairs_hook=pairs,parse_constant=constant)
    except (UnicodeDecodeError,json.JSONDecodeError,RecursionError) as error:
        raise InputError('Choose finite UTF-8 graph JSON.') from error


def decode_graph(source,frame=None):
    raw=mapping(strict_json(source),'Portable graph JSON')
    return Graph.read(raw,frame)


def encode_graph(graph):
    data=json.dumps(graph.payload(),ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2).encode()
    if len(data)>MAX_DOCUMENT:
        raise InputError('The native graph JSON exceeds its transport byte limit.')
    replay=decode_graph(data)
    if replay.fingerprint()!=graph.fingerprint():
        raise RuntimeError('The normal graph JSON encoder changed its source-graph content.')
    return data


def csv_text(value):
    if value is None:
        return ''
    return str(value)


def encode_atoms(graph):
    stream=StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=ATOM_COLUMNS,lineterminator='\n')
    writer.writeheader()
    for atom in graph.atoms:
        row={'id':atom.id,'element':atom.element,'charge':atom.charge,'isotope':csv_text(atom.isotope),
             'attached_h':csv_text(atom.hydrogens),'drawing_x':atom.xy[0],'drawing_y':atom.xy[1],
             'source_x':atom.source[0] if atom.source else '', 'source_y':atom.source[1] if atom.source else '',
             'label':atom.label,'role':atom.role,'source_box_json':json.dumps(atom.source_box) if atom.source_box else '',
             'note':atom.note}
        writer.writerow(row)
    return stream.getvalue().encode('utf-8-sig')


def encode_bonds(graph):
    stream=StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=BOND_COLUMNS,lineterminator='\n')
    writer.writeheader()
    for bond in graph.bonds:
        writer.writerow({'id':bond.id,'a':bond.a,'b':bond.b,'order':bond.order,'style':bond.style,
                         'source_path_json':json.dumps(bond.source_path),'note':bond.note})
    return stream.getvalue().encode('utf-8-sig')


def csv_rows(source,columns,maximum):
    data=read_bytes(source)
    try:
        text=data.decode('utf-8-sig')
        reader=csv.DictReader(StringIO(text,newline=''))
        if tuple(reader.fieldnames or ())!=tuple(columns):
            raise InputError('The graph CSV header does not match its declared atom or bond table.')
        rows=[]
        for row in reader:
            if len(rows)>=maximum:
                raise InputError('The graph CSV has too many rows.')
            if None in row or any(value is None for value in row.values()):
                raise InputError('Each graph CSV row must have the declared number of fields.')
            rows.append(row)
        return rows
    except (UnicodeDecodeError,csv.Error) as error:
        raise InputError('Choose a valid UTF-8 graph CSV file.') from error


def optional_integer(value,label):
    if value=='':
        return None
    try:
        result=int(value)
    except (ValueError,TypeError) as error:
        raise InputError(f'{label} must be an integer or a blank cell.') from error
    if str(result)!=str(value).strip():
        raise InputError(f'{label} must be written as an integer.')
    return result


def required_number(value,label):
    from .values import value_range
    return value_range(value,label,-100000,100000)


def decode_tables(atom_source,bond_source,frame,title='Imported graph tables'):
    atom_rows=csv_rows(atom_source,ATOM_COLUMNS,120)
    bond_rows=csv_rows(bond_source,BOND_COLUMNS,180)
    atoms=[]
    for row in atom_rows:
        source_x=row['source_x']
        source_y=row['source_y']
        if bool(source_x)!=bool(source_y):
            raise InputError('Original source X and Y must both be present or both be blank.')
        source=[required_number(source_x,'Original x'),required_number(source_y,'Original y')] if source_x else None
        box=strict_json(row['source_box_json']) if row['source_box_json'] else None
        atoms.append({'id':row['id'],'element':row['element'],'charge':optional_integer(row['charge'],'Formal charge'),
                      'isotope':optional_integer(row['isotope'],'Isotope mass number'),
                      'hydrogens':optional_integer(row['attached_h'],'Attached H count'),
                      'xy':[required_number(row['drawing_x'],'Drawing x'),required_number(row['drawing_y'],'Drawing y')],
                      'source':source,'label':row['label'],'role':row['role'],'source_box':box,'note':row['note']})
    bonds=[]
    for row in bond_rows:
        path=strict_json(row['source_path_json']) if row['source_path_json'] else []
        bonds.append({'id':row['id'],'a':row['a'],'b':row['b'],'order':optional_integer(row['order'],'Bond order'),
                      'style':row['style'],'source_path':path,'note':row['note']})
    raw={'title':text_value(title,'Graph table title',120),'atoms':atoms,'bonds':bonds,
         'notes':'Imported from explicit atom and bond CSV tables; no automatic chemical interpretation.'}
    return Graph.read(raw,frame)


def report_csv(report):
    stream=StringIO(newline='')
    writer=csv.writer(stream,lineterminator='\n')
    writer.writerow(['path','type','value'])
    def visit(path,value,depth=0):
        if depth>12:
            raise InputError('The report nesting exceeds the CSV transport limit.')
        if isinstance(value,dict):
            for key,item in value.items():
                visit(path+'/'+str(key),item,depth+1)
        elif isinstance(value,list):
            if len(value)>3000:
                raise InputError('The report has too many rows for a flat CSV export.')
            for i,item in enumerate(value):
                visit(path+'/'+str(i),item,depth+1)
        else:
            writer.writerow([path,type(value).__name__,json.dumps(value,ensure_ascii=False,allow_nan=False)])
    visit('',report)
    output=stream.getvalue().encode('utf-8-sig')
    if len(output)>5*1024**2:
        raise InputError('The report CSV exceeds its five-megabyte limit.')
    return output
