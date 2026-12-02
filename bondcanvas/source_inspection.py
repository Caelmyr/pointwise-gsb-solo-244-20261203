"""Read actual paper pixels behind manual graph anchors without inventing bonds."""
import numpy as np
from scipy.ndimage import map_coordinates
from .values import InputError,integer,value_range,sequence
from .geometry import clip_ends


def native_point(frame,x,y,radius=3):
    ix=integer(round(x),'Original pixel x',0,frame.shape[1]-1)
    iy=integer(round(y),'Original pixel y',0,frame.shape[0]-1)
    r=integer(radius,'Original point aperture radius',0,18)
    yy,xx=np.mgrid[max(0,iy-r):min(frame.shape[0],iy+r+1),max(0,ix-r):min(frame.shape[1],ix+r+1)]
    selected=(xx-ix)**2+(yy-iy)**2<=r*r if r else np.ones(xx.shape,dtype=bool)
    observed=frame.valid[max(0,iy-r):min(frame.shape[0],iy+r+1),max(0,ix-r):min(frame.shape[1],ix+r+1)]&selected
    rgb=frame.rgb[max(0,iy-r):min(frame.shape[0],iy+r+1),max(0,ix-r):min(frame.shape[1],ix+r+1)]
    n=int(observed.sum())
    total=int(selected.sum())
    center=frame.valid[iy,ix]
    return {'x':ix,'y':iy,'center_rgb':frame.rgb[iy,ix].astype(int).tolist() if center else None,
            'center_supported':bool(center),'aperture_radius_px':r,'observed_pixels':n,'requested_pixels':total,
            'observed_fraction':n/max(1,total),'mean_rgb':np.mean(rgb[observed],axis=0).tolist() if n else None,
            'minimum_rgb':np.min(rgb[observed],axis=0).astype(int).tolist() if n else None,
            'original_sha256':frame.metadata.original_sha256,'support_sha256':frame.metadata.support_sha256}


def box_reading(frame,bounds):
    left,top,right,bottom=bounds
    x1=max(0,int(np.floor(left)))
    y1=max(0,int(np.floor(top)))
    x2=min(frame.shape[1],int(np.ceil(right)))
    y2=min(frame.shape[0],int(np.ceil(bottom)))
    if x2<=x1 or y2<=y1:
        raise InputError('The original label box has no native pixel centers.')
    support=frame.valid[y1:y2,x1:x2]
    rgb=frame.rgb[y1:y2,x1:x2]
    values=rgb[support]
    n=len(values)
    if n:
        luma=values.astype(float).mean(axis=1)
        summary={'mean_rgb':values.mean(axis=0).tolist(),'minimum_mean_channel':float(luma.min()),
                 'maximum_mean_channel':float(luma.max()),'dark_fraction_below_128':float((luma<128).mean())}
    else:
        summary={'mean_rgb':None,'minimum_mean_channel':None,'maximum_mean_channel':None,'dark_fraction_below_128':None}
    return {'bounds':[x1,y1,x2,y2],'observed_pixels':n,'pixel_count':int(support.size),
            'fully_supported':bool(support.all()),**summary}


def supported_rgb_samples(frame,points):
    points=np.asarray(points,dtype=float)
    coordinates=np.vstack([points[:,1],points[:,0]])
    weights=map_coordinates(frame.valid.astype(float),coordinates,order=1,mode='constant',cval=0)
    channels=[]
    for channel in range(3):
        field=np.where(frame.valid,frame.rgb[:,:,channel],0).astype(float)
        data=map_coordinates(field,coordinates,order=1,mode='constant',cval=0)
        channels.append(data)
    rgb=np.column_stack(channels)
    good=weights>=1-1e-8
    return rgb,good,weights


def polyline_samples(vertices,pitch=1,maximum=1600):
    vertices=np.asarray(vertices,dtype=float)
    if len(vertices)<2:
        raise InputError('An original trace needs at least two points.')
    segments=np.diff(vertices,axis=0)
    lengths=np.linalg.norm(segments,axis=1)
    if np.any(lengths<1e-8):
        raise InputError('Consecutive original trace points must be distinct.')
    total=float(lengths.sum())
    n=int(np.ceil(total/pitch))+1
    if n>maximum:
        raise InputError('This original bond trace exceeds the profile sample budget.')
    distances=np.linspace(0,total,n)
    cumulative=np.r_[0,np.cumsum(lengths)]
    index=np.minimum(np.searchsorted(cumulative,distances,side='right')-1,len(lengths)-1)
    points=vertices[index]+segments[index]/lengths[index,None]*(distances-cumulative[index])[:,None]
    return points,distances


def consecutive_runs(flags):
    values=np.asarray(flags,dtype=bool)
    if not len(values):
        return []
    starts=np.r_[0,np.flatnonzero(values[1:]!=values[:-1])+1]
    ends=np.r_[starts[1:],len(values)]
    return [{'start_index':int(a),'end_index_exclusive':int(b),'supported':bool(values[a])} for a,b in zip(starts,ends)]


def inspect_trace(frame,vertices,params=None):
    params=params or {}
    pitch=value_range(params.get('source_pitch_px',1),'Original trace sample spacing',.25,5)
    half_width=value_range(params.get('source_half_width_px',1.5),'Original bond sampling half width',0,6)
    threshold=value_range(params.get('ink_threshold',150),'Raw mean-channel dark threshold',1,254)
    points,distances=polyline_samples(vertices,pitch)
    tangents=np.gradient(points,axis=0)
    norm=np.linalg.norm(tangents,axis=1)
    normals=np.column_stack([-tangents[:,1],tangents[:,0]])/np.maximum(norm[:,None],1e-9)
    offsets=np.linspace(-half_width,half_width,max(1,int(np.ceil(2*half_width))+1))
    bands=points[:,None,:]+normals[:,None,:]*offsets[None,:,None]
    rgb,good,weights=supported_rgb_samples(frame,bands.reshape(-1,2))
    rgb=rgb.reshape(len(points),len(offsets),3)
    good=good.reshape(len(points),len(offsets))
    mean_channel=rgb.mean(axis=2)
    dark=(mean_channel<threshold)&good
    all_supported=good.all(axis=1)
    has_dark=dark.any(axis=1)&all_supported
    readings=[]
    for i,(point,distance) in enumerate(zip(points,distances)):
        valid=good[i]
        readings.append({'native_xy':point.tolist(),'distance_px':float(distance),
                         'fully_supported_band':bool(all_supported[i]),'observed_lateral_samples':int(valid.sum()),
                         'minimum_mean_channel':float(mean_channel[i][valid].min()) if valid.any() else None,
                         'dark_in_observed_band':bool(has_dark[i]) if all_supported[i] else None})
    return {'vertices':[list(v) for v in vertices],'readings':readings,'length_px':float(distances[-1]),
            'supported_band_fraction':float(all_supported.mean()),'dark_band_fraction':float(has_dark.sum()/max(1,all_supported.sum())),
            'support_runs':consecutive_runs(all_supported),'dark_runs':consecutive_runs(has_dark),
            'threshold':threshold,'scope':'Raw mean RGB along the manually nominated original stroke. Dark support is image evidence, not automatic chemical bond identification.'}


def source_report(frame,graph,params=None):
    params=params or {}
    anchors=[]
    for atom in graph.atoms:
        row={'atom_id':atom.id,'role':atom.role,'element_assignment':atom.element,'source':list(atom.source) if atom.source else None}
        if atom.source is None:
            row['point']=None
            row['source_status']='no original anchor'
        else:
            row['point']=native_point(frame,*atom.source,2)
            row['source_status']='observed anchor' if row['point']['center_supported'] else 'unobserved anchor'
        if atom.source_box is not None:
            row['label_box']=box_reading(frame,atom.source_box)
        anchors.append(row)
    atoms=graph.atom_map()
    traces=[]
    for bond in graph.bonds:
        first,second=atoms[bond.a],atoms[bond.b]
        vertices=list(bond.source_path)
        explicit=bool(vertices)
        if not vertices and first.source is not None and second.source is not None:
            def box(atom):
                if atom.source_box is None:
                    return None
                left,top,right,bottom=atom.source_box
                return {'left':left,'top':top,'right':right,'bottom':bottom}
            a,b=clip_ends(first.source,second.source,box(first),box(second),padding=1)
            if np.linalg.norm(a-b)>1:
                vertices=[a.tolist(),b.tolist()]
        if not vertices:
            traces.append({'bond_id':bond.id,'status':'no original trace','reason':'No manual path or pair of original endpoint anchors.'})
            continue
        try:
            reading=inspect_trace(frame,vertices,params)
            traces.append({'bond_id':bond.id,'status':'sampled','explicit_original_path':explicit,'reading':reading})
        except InputError as error:
            traces.append({'bond_id':bond.id,'status':'unavailable','reason':str(error)})
    return {'atoms':anchors,'bonds':traces,'original_sha256':frame.metadata.original_sha256,
            'support_sha256':frame.metadata.support_sha256,'manual_assignments':True,
            'warning':'Graph marks are user transcriptions. This source review neither performs OCR nor treats an unsupported mark as a confirmed molecular atom.'}
