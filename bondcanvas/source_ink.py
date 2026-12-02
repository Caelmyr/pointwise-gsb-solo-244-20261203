"""Observed ink support for manual paper tracing, without chemical OCR."""
import numpy as np
from scipy import ndimage
from .values import InputError,value_range,integer


def ink_field(frame,params):
    gray=frame.rgb.astype(float).mean(axis=2)
    threshold=value_range(params.get('ink_threshold',150),'Raw ink threshold',1,254)
    sigma=value_range(params.get('ink_smoothing_px',0),'Display-only ink smoothing',0,2)
    if sigma:
        weight=ndimage.gaussian_filter(frame.valid.astype(float),sigma,mode='constant')
        total=ndimage.gaussian_filter(np.where(frame.valid,gray,0),sigma,mode='constant')
        smoothed=np.zeros(gray.shape,dtype=float)
        np.divide(total,weight,out=smoothed,where=weight>1e-8)
        observed=frame.valid&(weight>=.99)
    else:
        smoothed=gray
        observed=frame.valid.copy()
    ink=(smoothed<threshold)&observed
    return gray,ink,observed


def ink_components(frame,params):
    gray,ink,observed=ink_field(frame,params)
    minimum=integer(params.get('ink_minimum_pixels',2),'Minimum ink-component pixels',1,300)
    labels,count=ndimage.label(ink,structure=np.ones((3,3),dtype=bool))
    objects=ndimage.find_objects(labels)
    components=[]
    height,width=frame.shape
    for i,box in enumerate(objects,1):
        if box is None:
            continue
        local=labels[box]==i
        area=int(local.sum())
        if area<minimum:
            continue
        yy,xx=np.nonzero(local)
        native_x=xx+box[1].start
        native_y=yy+box[0].start
        expanded=(slice(max(0,box[0].start-1),min(height,box[0].stop+1)),slice(max(0,box[1].start-1),min(width,box[1].stop+1)))
        support_edge=ndimage.binary_dilation(labels[expanded]==i)&~frame.valid[expanded]
        touches=bool(support_edge.any())
        components.append({'component':i,'pixels':area,'bounds':[box[1].start,box[0].start,box[1].stop,box[0].stop],
                           'centroid_native_xy':[float(native_x.mean()),float(native_y.mean())],
                           'mean_channel':float(gray[box][local].mean()),
                           'touches_image_edge':bool(box[1].start==0 or box[0].start==0 or box[1].stop==width or box[0].stop==height),
                           'touches_unobserved':touches})
    report={'ink_components':components,'component_count':len(components),'all_connected_count':count,
            'threshold':params.get('ink_threshold',150),'observed_pixels':int(observed.sum()),'ink_pixels':int(ink.sum()),
            'scope':'Connected dark original pixels only. A component can be a letter, bond, dust or several touching symbols; no atom/bond identity is assigned.',
            'decision':{'usable':bool(observed.any()),'reason':'Use observed ink regions as aids to manual graph marking.'}}
    arrays={'main':gray.astype(np.float32),'support':observed,'ink':ink,'ink_components':labels.astype(np.int32)}
    return report,arrays


def ink_region(frame,x,y,params):
    ix=integer(round(x),'Original ink x',0,frame.shape[1]-1)
    iy=integer(round(y),'Original ink y',0,frame.shape[0]-1)
    report,arrays=ink_components(frame,params)
    label=int(arrays['ink_components'][iy,ix])
    found=next((row for row in report['ink_components'] if row['component']==label),None)
    return {'native_xy':[ix,iy],'supported':bool(frame.valid[iy,ix]),'component':found,
            'note':'A dark-component pick is not a chemically interpreted atom or bond.'}


def paper_quality(frame,params):
    gray=frame.rgb.astype(float).mean(axis=2)
    observed=frame.valid
    values=gray[observed]
    if not len(values):
        raise InputError('The paper image has no observed pixels.')
    yy,xx=np.mgrid[:frame.shape[0],:frame.shape[1]]
    clipped_dark=(gray<=1)&observed
    clipped_light=(gray>=254)&observed
    histogram,edges=np.histogram(values,bins=32,range=(0,256))
    margin=integer(params.get('paper_margin_px',12),'Paper edge margin',1,100)
    border=((xx<margin)|(yy<margin)|(xx>=frame.shape[1]-margin)|(yy>=frame.shape[0]-margin))&observed
    inner=observed&~border
    report={'shape':list(frame.shape),'observed_fraction':float(observed.mean()),
            'raw_mean_channel_range':[float(values.min()),float(values.max())],
            'near_black_pixels':int(clipped_dark.sum()),'near_white_pixels':int(clipped_light.sum()),
            'border_mean_channel':float(gray[border].mean()) if border.any() else None,
            'interior_mean_channel':float(gray[inner].mean()) if inner.any() else None,
            'histogram':[{'lower':float(edges[i]),'upper_exclusive':float(edges[i+1]),'pixels':int(n)} for i,n in enumerate(histogram)],
            'scope':'Raw display-channel paper-image quality, not optical density or chemical concentration.',
            'decision':{'usable':True,'reason':'Original bytes and independent support remain unchanged by this diagnostic.'}}
    return report,{'main':gray.astype(np.float32),'support':observed.copy(),'near_black':clipped_dark,'near_white':clipped_light}
