from __future__ import annotations
import json, re
from pathlib import Path
import numpy as np
import pandas as pd
import rasterio
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from scipy import ndimage
from pyproj import Transformer
from shapely.geometry import LineString, Point, mapping
from shapely.ops import transform as geometry_transform

ROOT=Path(__file__).resolve().parents[1]
REVIEW=ROOT/"Results/QC/Event_Scenes/Visual_Review/event_scene_visual_review_template.csv"
RAW=ROOT/"Data/Raw/Event_Scenes/S1"
OUT=ROOT/"Results/QC/Event_Scenes/S1_Candidate_Waterlines"
EXPECTED="EPSG:32629"
MIN_POINTS=8
MAX_ROW_GAP=2

def otsu(v):
    v=v[np.isfinite(v)]
    if v.size<100 or np.nanmin(v)==np.nanmax(v): return float(np.nanmedian(v)) if v.size else 0.0
    lo,hi=np.percentile(v,[1,99])
    if hi<=lo: lo,hi=float(v.min()),float(v.max())
    hist,edges=np.histogram(v,bins=256,range=(lo,hi))
    p=hist.astype(float)/max(hist.sum(),1)
    c=(edges[:-1]+edges[1:])/2
    w=np.cumsum(p); m=np.cumsum(p*c); mt=m[-1]
    den=w*(1-w); score=np.zeros_like(den)
    ok=den>0; score[ok]=(mt*w[ok]-m[ok])**2/den[ok]
    return float(c[int(np.argmax(score))])

def segments_from_threshold(arr,valid,threshold,transform):
    water=(arr<=threshold)&valid
    water=ndimage.median_filter(water.astype(np.uint8),size=3).astype(bool)&valid
    labels,n=ndimage.label(water,structure=np.ones((3,3),np.uint8))
    edge=max(2,min(5,water.shape[1]//30))
    touching=np.unique(labels[:,:edge]);touching=touching[touching!=0]
    ocean=np.isin(labels,touching) if len(touching) else np.zeros_like(water)
    points=[]
    for row in range(water.shape[0]):
        cols=np.flatnonzero(ocean[row])
        if not cols.size: continue
        col=int(cols[-1])
        if col+1>=water.shape[1] or not valid[row,col+1] or ocean[row,col+1]: continue
        x,y=transform*(col+1,row+0.5)
        points.append((row,float(x),float(y)))
    segs=[];cur=[]
    for p in points:
        if cur and p[0]-cur[-1][0]>MAX_ROW_GAP+1:
            if len(cur)>=MIN_POINTS:segs.append(cur)
            cur=[]
        cur.append(p)
    if len(cur)>=MIN_POINTS:segs.append(cur)
    return water,points,segs

def stretch(a,valid):
    z=a[valid&np.isfinite(a)]
    if not z.size:return np.zeros(a.shape)
    lo,hi=np.percentile(z,[2,98])
    if hi<=lo: hi=lo+1
    return np.clip((a-lo)/(hi-lo),0,1)

def safe(v):return re.sub(r"[^A-Za-z0-9_.-]+","_",str(v))

def main():
    if not REVIEW.exists():raise SystemExit(f"Visual review table missing: {REVIEW}")
    review=pd.read_csv(REVIEW,low_memory=False)
    s1=review[(review.sensor.astype(str).str.upper()=="S1")&(review.visual_decision_ACCEPT_REJECT.astype(str).str.upper()=="ACCEPT")].copy()
    if s1.empty:raise SystemExit("No visually accepted S1 scene roles found.")
    if s1.item_id.isna().any():raise SystemExit("S1 accepted list contains null item IDs.")
    OUT.mkdir(parents=True,exist_ok=True)
    to_ll=Transformer.from_crs(EXPECTED,"EPSG:4326",always_xy=True)
    lines=[];points_out=[];quality=[]
    pdf=OUT/"Figure_S1_candidate_waterlines_QA.pdf"
    with PdfPages(pdf) as pages:
        for i,row in s1.sort_values("acquisition_utc").reset_index(drop=True).iterrows():
            item=str(row.item_id);date=pd.to_datetime(row.acquisition_utc,utc=True).strftime("%Y%m%d")
            paths={pol:RAW/f"{date}_{item}_{pol.lower()}.tif" for pol in ("VV","VH")}
            missing=[str(p) for p in paths.values() if not p.exists()]
            if missing:
                quality.append({"item_id":item,"acquisition_utc":row.acquisition_utc,"event_id":row.event_id,"role":row.role,"status":"MISSING_ASSET","missing_assets":";".join(missing)})
                continue
            arrays={};valids={};trans=None;crs=None
            for pol,p in paths.items():
                with rasterio.open(p) as ds:
                    a=ds.read(1).astype(np.float32);ok=np.isfinite(a)&(a>0)&(a!=ds.nodata if ds.nodata is not None else True)
                    if ds.crs is None or ds.crs.to_string()!=EXPECTED: raise RuntimeError(f"Unexpected CRS: {p}: {ds.crs}")
                    if trans is None:trans=ds.transform;crs=ds.crs;shape=ds.shape
                    elif ds.transform!=trans or ds.crs!=crs or ds.shape!=shape:raise RuntimeError(f"VV/VH grid mismatch: {item}")
                    log=10*np.log10(np.maximum(a,1))
                    arrays[pol]=ndimage.median_filter(log,size=3)
                    valids[pol]=ok
            stat={}
            colors={"VV":"#00e5ff","VH":"#ffbf00"}
            fig,axes=plt.subplots(1,2,figsize=(13,7.4),constrained_layout=True)
            extent=[trans.c,trans.c+trans.a*shape[1],trans.f+trans.e*shape[0],trans.f]
            for ax,pol in zip(axes,("VV","VH")):
                a=arrays[pol];valid=valids[pol]
                thr=otsu(a[valid])
                water,pts,segs=segments_from_threshold(a,valid,thr,trans)
                stat[pol]=(thr,valid,water,pts,segs)
                ax.imshow(stretch(a,valid),extent=extent,origin="upper",cmap="gray",vmin=0,vmax=1,interpolation="nearest")
                ax.set_title(f"Sentinel-1 {pol} source intensity (log display)")
                ax.set_xlabel("Easting (m)");ax.set_ylabel("Northing (m)")
                for si,seg in enumerate(segs):
                    line=LineString([(p[1],p[2]) for p in seg])
                    if line.length<=0:continue
                    lines.append({"item_id":item,"acquisition_utc":str(row.acquisition_utc),"event_id":str(row.event_id),"event_role":str(row.role),
                                  "polarization":pol,"threshold_log10_source_value":thr,"segment_id":si,"n_rows":len(seg),
                                  "line_length_m":float(line.length),"geometry":line})
                    xs,ys=line.xy;ax.plot(xs,ys,color=colors[pol],lw=1.35)
                    for p in seg:
                        points_out.append({"item_id":item,"acquisition_utc":str(row.acquisition_utc),"event_id":str(row.event_id),"event_role":str(row.role),
                                           "polarization":pol,"threshold_log10_source_value":thr,"row":int(p[0]),"easting_utm29_m":p[1],"northing_utm29_m":p[2]})
                ax.text(.02,.02,f"candidate boundary; Otsu={thr:.3f}; points={len(pts)}; segments={len(segs)}",
                        transform=ax.transAxes,color="white",fontsize=8,bbox={"facecolor":"black","alpha":.55,"pad":3})
            fig.suptitle(f"{item}\n{str(row.acquisition_utc)[:19]} UTC | {row.event_id} {row.role}",fontsize=12,fontweight="bold")
            fig.text(.5,.025,"Uncalibrated source-intensity candidates only. VV and VH are kept separate; no shoreline is selected automatically.",ha="center",fontsize=8)
            pages.savefig(fig,dpi=150)
            fig.savefig(OUT/f"{safe(item)}_candidate_QA.png",dpi=130)
            plt.close(fig)
            record={"item_id":item,"acquisition_utc":row.acquisition_utc,"event_id":row.event_id,"role":row.role,"status":"PROCESSED"}
            for pol in ("VV","VH"):
                thr,valid,water,pts,segs=stat[pol]
                record[f"{pol.lower()}_threshold_log10_source_value"]=thr
                record[f"{pol.lower()}_valid_fraction_percent"]=100*float(valid.mean())
                record[f"{pol.lower()}_water_fraction_percent"]=100*float(water.sum()/max(valid.sum(),1))
                record[f"{pol.lower()}_transition_points"]=len(pts)
                record[f"{pol.lower()}_segments"]=len(segs)
            quality.append(record)
            print(f"{i+1}/{len(s1)} {str(row.acquisition_utc)[:10]} {row.event_id} {row.role}: VV/VH candidates processed",flush=True)

    def geojson(frame,geometry_col):
        features=[]
        for rec in frame.to_dict("records"):
            geom=geometry_transform(to_ll.transform,rec.pop(geometry_col))
            props={}
            for k,v in rec.items():
                if isinstance(v,np.generic):v=v.item()
                if pd.isna(v):v=None
                props[k]=v
            features.append({"type":"Feature","geometry":mapping(geom),"properties":props})
        return {"type":"FeatureCollection","features":features}
    line_path=OUT/"s1_candidate_waterlines_WGS84.geojson"
    point_path=OUT/"s1_candidate_transitions_UTM29N.csv.gz"
    if lines:
        line_path.write_text(json.dumps(geojson(pd.DataFrame(lines),"geometry"),ensure_ascii=False),encoding="utf-8")
        pd.DataFrame(points_out).to_csv(point_path,index=False,compression="gzip",encoding="utf-8")
    else:
        line_path.write_text(json.dumps({"type":"FeatureCollection","features":[]}),encoding="utf-8")
    q=pd.DataFrame(quality);qpath=OUT/"s1_candidate_waterline_quality.csv";q.to_csv(qpath,index=False,encoding="utf-8-sig")
    meta={"accepted_s1_scene_roles":int(len(s1)),"processed_scene_roles":int((q.status=="PROCESSED").sum()),
          "candidate_segments":int(len(lines)),"candidate_transition_points":int(len(points_out)),
          "method":"per-scene Otsu threshold on log10 of source COG values, 3x3 median filter, water component connected to western AOI edge, row-wise outer boundary",
          "source_calibration":"The input rasters are source COG values and were not calibrated here to sigma0/gamma0; threshold values are scene-relative.",
          "outputs":{"quality":str(qpath),"lines":str(line_path),"points":str(point_path),"qa_pdf":str(pdf)}}
    (OUT/"s1_candidate_waterline_run_summary.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
    (OUT/"interpretation_limits_FR.txt").write_text(
        "Les limites VV/VH sont des candidats issus d'un seuil Otsu calculé séparément par scène sur log10 des valeurs source, après filtre médian 3x3 et connexion au bord marin ouest. Les valeurs n'ont pas été calibrées ici en sigma0/gamma0 et aucun contrôle de marée, vent, géométrie d'incidence, speckle résiduel ou position terrain n'est appliqué. Les couches VV et VH restent distinctes; elles ne constituent pas des lignes de rivage validées et ne doivent pas être fusionnées aux candidats optiques avant analyse du biais inter-capteur. Vérifier le PDF scène par scène.\n",encoding="utf-8")
    print("Sentinel-1 candidate waterline extraction complete; source COGs were read only.")
    print(f"Scene roles: {meta['processed_scene_roles']}/{meta['accepted_s1_scene_roles']}; candidate segments/points: {meta['candidate_segments']}/{meta['candidate_transition_points']}")
    print(f"QA PDF: {pdf}")
    print(f"Line candidates: {line_path}")
    print(f"Quality table: {qpath}")
    print("VV/VH outputs are screening candidates, not validated shoreline positions.")

if __name__=="__main__":main()
