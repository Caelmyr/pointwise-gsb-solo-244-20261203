"""Read-only reconstruction of a manual graph's append-only revision ledger."""
from contextlib import closing
import json
from .model import Graph
from .values import InputError
from .differences import compare_revisions


def inspect_revisions(store,key):
    current=store.find_diagram(key)
    frame=store.load_frame(store.find_capture(current['capture_id'],current['workspace_id']))
    with closing(store.connect()) as connection:
        rows=connection.execute('SELECT * FROM diagram_revision WHERE diagram_id=? ORDER BY revision',(key,)).fetchall()
    if not rows:
        raise InputError('This drawing has no retained revision history.')
    previous=None
    summaries=[]
    expected=1
    all_valid=True
    for row in rows:
        problems=[]
        revision=row['revision']
        if revision!=expected:
            problems.append('Revision sequence has a gap.')
        expected=revision+1
        graph=None
        try:
            graph=Graph.read(json.loads(row['document']),frame)
        except (InputError,ValueError,TypeError) as error:
            problems.append('The retained graph cannot be reconstructed: '+str(error))
        if graph is not None and graph.fingerprint()!=row['fingerprint']:
            problems.append('The retained graph fingerprint differs from its ledger claim.')
        summary={'revision':revision,'operation':row['operation'],'recorded_at':row['recorded_at'],
                 'valid':not problems,'problems':problems,'stored_fingerprint':row['fingerprint']}
        if graph is not None:
            summary['atom_count']=len(graph.atoms)
            summary['bond_count']=len(graph.bonds)
            summary['computed_fingerprint']=graph.fingerprint()
            if previous is not None:
                summary['change_from_previous']=compare_revisions(previous,graph)
            previous=graph
        else:
            previous=None
        all_valid=all_valid and not problems
        summaries.append(summary)
    latest=rows[-1]
    current_checks={'same_last_revision':latest['revision']==current['revision'],
                    'same_last_fingerprint':latest['fingerprint']==current['fingerprint'],
                    'same_last_document':json.loads(latest['document'])==current['document']}
    return {'diagram_id':key,'revision_count':len(rows),'all_revisions_reconstruct':all_valid,
            'current_matches_last_revision':all(current_checks.values()),'current_checks':current_checks,
            'revisions':summaries,'source_original_sha256':frame.metadata.original_sha256,
            'scope':'Read-only revision/source integrity. Historical chemical assignments remain manual evidence, not approved identities.'}
