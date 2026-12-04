from __future__ import annotations
import argparse, csv, hashlib, json, re, time, sys
from pathlib import Path
from urllib.parse import quote
import requests

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'References' / 'Catalog'
PDF_DIR = ROOT / 'References' / 'PDF'
QUERIES = [
    'Sentinel-1 SAR shoreline extraction sandy beach validation',
    'Sentinel-1 Sentinel-2 shoreline comparison waterline',
    'SAR optical fusion shoreline cloud contaminated satellite',
    'storm event beach shoreline response satellite time series',
    'post-storm beach recovery satellite-derived shoreline',
    'storm impact sandy beach morphology wave climate',
    'satellite shoreline accuracy site dependent beach slope tide',
    'shoreline waterline uncertainty wave setup runup tide satellite',
    'Sentinel-1 coastal waterline detection radar incidence angle',
    'multi-sensor shoreline mapping validation optical radar',
    'shoreline change detection Landsat Sentinel-2 coastal storm',
    'beach width change storm satellite imagery recovery',
    'Sentinel-2 shoreline extraction validation CoastSat',
    'SAR-derived shoreline position uncertainty sandy beach',
    'coastal storm response transferability multiple beaches',
    'storm sequencing beach recovery wave reanalysis',
    'coastal shoreline position error budget remote sensing',
    'Morocco Atlantic coast shoreline change satellite beach',
    'Moroccan Mediterranean shoreline morphology remote sensing',
    'coastal morphodynamics multi-site satellite storm response',
    'Sentinel-1 GRD shoreline extraction open access',
    'optical and SAR satellite coastal waterline extraction method',
    'wave direction beach rotation shoreline storms remote sensing',
    'open source satellite-derived shoreline monitoring toolbox',
]
FIELDS = 'id,doi,title,publication_year,type,authorships,primary_location,open_access,best_oa_location,locations,abstract_inverted_index,cited_by_count'
SESSION = requests.Session()
SESSION.headers.update({'User-Agent':'AgadirSAROpticalStormShorelineResearch/1.0 (open-access literature inventory)'})

def abstract_text(index):
    if not index:
        return ''
    words=[]
    for word, positions in index.items():
        for pos in positions:
            words.append((pos, word))
    return ' '.join(w for _,w in sorted(words))

def urls_for_pdf(work):
    locations=[]
    if work.get('best_oa_location'):
        locations.append(work['best_oa_location'])
    locations += work.get('locations') or []
    result=[]; seen=set()
    for loc in locations:
        url=(loc or {}).get('pdf_url')
        if url and url not in seen:
            result.append({'url':url,'landing':(loc or {}).get('landing_page_url') or '',
                           'version':(loc or {}).get('version') or '',
                           'license':(loc or {}).get('license') or ''})
            seen.add(url)
    return result

def authors(work):
    return '; '.join(a.get('author',{}).get('display_name','') for a in work.get('authorships',[]) if a.get('author'))

def journal(work):
    p=(work.get('primary_location') or {}).get('source') or {}
    return p.get('display_name','')

def score(work):
    title=(work.get('title') or '').lower()
    abstract=abstract_text(work.get('abstract_inverted_index')).lower()
    alltext=title+' '+abstract
    score=0
    groups={
      'beach morphology':(['beach','shoreface','intertidal','dune','coastal morphology','morphodynamic'],4),
      'storm response':(['storm','recovery','extreme wave','post-storm','resilience'],4),
      'remote sensing':(['satellite','remote sensing','landsat','sentinel','sar','optical'],3),
      'uncertainty':(['uncertainty','accuracy','error','validation','benchmark','bias'],2),
      'shoreline methods':(['shoreline','waterline','coastline','beach width'],2),
    }
    for terms, weight in groups.values():
        if any(t in title for t in terms): score += weight
        elif any(t in abstract for t in terms): score += max(1,weight-2)
    if work.get('type')=='review': score+=1
    return score

def category(work):
    text=((work.get('title') or '')+' '+abstract_text(work.get('abstract_inverted_index'))).lower()
    if any(x in text for x in ['storm','post-storm','recovery','extreme wave']): return 'Storm impacts and beach recovery'
    if any(x in text for x in ['uncertainty','accuracy','error budget','validation','benchmark']): return 'Uncertainty and validation'
    if any(x in text for x in ['sentinel-1','sar','synthetic aperture','radar']): return 'SAR and multisensor shoreline mapping'
    if any(x in text for x in ['sentinel-2','landsat','satellite','remote sensing','coastsat']): return 'Satellite mapping of coastal morphology'
    if any(x in text for x in ['wave climate','wave energy','wave direction','wave forcing']): return 'Wave forcing and coastal response'
    return 'Coastal landforms and morphodynamics'

def main():
    ap=argparse.ArgumentParser(description='Inventory open-access SAR/optical shoreline and storm-response papers; download only verified OA PDFs.')
    ap.add_argument('--target',type=int,default=70)
    ap.add_argument('--per-query',type=int,default=80)
    ap.add_argument('--download',action='store_true')
    ap.add_argument('--year-min',type=int,default=1990)
    args=ap.parse_args()
    OUT.mkdir(parents=True,exist_ok=True); PDF_DIR.mkdir(parents=True,exist_ok=True)
    records={}
    for qi,q in enumerate(QUERIES,1):
        params={'search':q,'filter':'is_oa:true,type:article','per-page':min(args.per_query,100),'select':FIELDS}
        try:
            response=SESSION.get('https://api.openalex.org/works',params=params,timeout=60)
            response.raise_for_status(); payload=response.json()
        except Exception as exc:
            print(f'Query {qi}/{len(QUERIES)} failed: {q}: {exc}'); continue
        for w in payload.get('results',[]):
            doi=(w.get('doi') or '').lower().replace('https://doi.org/','').strip()
            if not doi or int(w.get('publication_year') or 0)<args.year_min or not abstract_text(w.get('abstract_inverted_index')):
                continue
            urls=urls_for_pdf(w)
            if not urls: continue
            if doi not in records or score(w)>records[doi]['relevance_score']:
                records[doi]={
                    'openalex_id':w.get('id',''),'doi':doi,'title':w.get('title',''),
                    'year':w.get('publication_year'),'type':w.get('type',''),'authors':authors(w),
                    'journal':journal(w),'abstract':abstract_text(w.get('abstract_inverted_index')),
                    'cited_by_count':w.get('cited_by_count',0),'category':category(w),
                    'pdf_candidates':urls,'relevance_score':score(w),'pdf_status':'pending',
                    'pdf_path':'','sha256':'','bytes':0,'source_query':q
                }
        print(f'Catalogued query {qi}/{len(QUERIES)}: {q}; total OA full-text candidates={len(records)}',flush=True)
        time.sleep(0.25)
    ranked=sorted(records.values(),key=lambda r:(r['relevance_score'],r['cited_by_count'],r['year'] or 0),reverse=True)
    ranked=ranked[:max(args.target*3,args.target)]
    if args.download:
        successes=0
        for i,r in enumerate(ranked,1):
            surname=(r['authors'].split(';')[0].split(',')[0].split()[-1] if r['authors'] else 'Unknown')
            slug=re.sub(r'[^a-z0-9]+','_',r['title'].lower()).strip('_')[:62]
            filename=f"{int(r['year'] or 0)}_{surname}_{slug}.pdf"
            path=PDF_DIR/filename
            if path.exists() and path.stat().st_size>12000 and path.open('rb').read(5)==b'%PDF-':
                r['pdf_status']='downloaded_existing'; r['pdf_path']=str(path.relative_to(ROOT)); r['bytes']=path.stat().st_size
                r['sha256']=hashlib.sha256(path.read_bytes()).hexdigest(); successes+=1
                print(f'Existing {successes}: {filename}');
                if successes>=args.target: break
                continue
            ok=False
            for candidate in r['pdf_candidates']:
                try:
                    resp=SESSION.get(candidate['url'],timeout=(15,45),stream=True,allow_redirects=True)
                    if resp.status_code!=200: resp.close(); continue
                    temp=path.with_suffix('.pdf.part'); digest=hashlib.sha256(); size=0; head=b''
                    with temp.open('wb') as f:
                        for chunk in resp.iter_content(1024*512):
                            if not chunk: continue
                            if len(head)<5: head+=(chunk[:5-len(head)])
                            f.write(chunk); digest.update(chunk); size+=len(chunk)
                    resp.close()
                    if head!=b'%PDF-' or size<12000:
                        temp.unlink(missing_ok=True); continue
                    temp.replace(path)
                    r['pdf_status']='downloaded'; r['pdf_path']=str(path.relative_to(ROOT)); r['bytes']=size; r['sha256']=digest.hexdigest(); r['pdf_url_used']=candidate['url']; r['pdf_version']=candidate['version']; r['license']=candidate['license']; ok=True; successes+=1
                    print(f'Downloaded {successes}/{args.target}: {filename} ({size/1e6:.1f} MB)',flush=True)
                    time.sleep(0.35); break
                except Exception as exc:
                    r['last_error']=str(exc)[:300]
            if not ok and not r['pdf_status'].startswith('downloaded'):
                r['pdf_status']='failed'
            if successes>=args.target: break
        print(f'PDFs downloaded/retained: {successes}; requested: {args.target}',flush=True)
    selected=[r for r in ranked if r.get('pdf_status') in ('downloaded','downloaded_existing')][:args.target] if args.download else ranked[:args.target]
    (OUT/'openalex_candidate_catalog.json').write_text(json.dumps(ranked,ensure_ascii=False,indent=2),encoding='utf-8')
    fields=['openalex_id','doi','title','year','type','authors','journal','category','relevance_score','cited_by_count','abstract','source_query','pdf_status','pdf_path','bytes','sha256','pdf_url_used','pdf_version','license','pdf_candidates']
    with (OUT/'open_access_reference_catalog.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(selected)
    print(f'Catalog rows: {len(selected)}; catalog file: {OUT/"open_access_reference_catalog.csv"}')
    if args.download and len(selected)<args.target: raise SystemExit(f'Need {args.target} downloadable PDFs; only {len(selected)} verified PDFs succeeded. Re-run to retry or expand query list.')
if __name__=='__main__': main()
