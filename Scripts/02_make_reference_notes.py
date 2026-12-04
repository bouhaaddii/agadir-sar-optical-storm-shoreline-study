from __future__ import annotations
import csv,re,hashlib,logging
from difflib import SequenceMatcher
from pathlib import Path
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pypdf import PdfReader
logging.getLogger('pypdf').setLevel(logging.ERROR)
ROOT=Path(__file__).resolve().parents[1]; CAT=ROOT/'References/Catalog/open_access_reference_catalog.csv'; OUT=ROOT/'References/Notes_Word'; OUT.mkdir(parents=True,exist_ok=True)
EXCLUDE=['mangrove','groundwater','cliff dynamics','vegetation after','hydrogeology',
         'ship wake','ship wakes','reef islands','beach forest','coastal boulder',
         'vegetation mapping','groundwater gradients','reef-fringed beach',
         'coastal vegetation and urban characteristics','submerged sandbar crest',
         "tourist coastal areas","storm-induced erosion process on sandy beach profile in medium-scale flume",
         'rugulopteryx okamurae']

def relevance(row):
 t=(row['title']+' '+row['abstract']).lower()
 coastal=any(x in t for x in ['beach','shoreline','shoreface','coastline','waterline','coastal morpholog','barrier response'])
 observing=any(x in t for x in ['satellite','remote sensing','sentinel','landsat','sar','radar','optical','storm','wave'])
 return 'Référence centrale' if coastal and observing and not any(x in t for x in EXCLUDE) else 'Contexte complémentaire'
def guide(row):
 title=row['title'].lower()
 # Use the title alone for topical labeling. Abstracts often mention other
 # sensors/processes in passing and must not override the paper's main theme.
 radar_title=any(x in title for x in ['sentinel-1','synthetic aperture','radar','terrasar']) or bool(re.search(r'\bsar\b',title))
 if radar_title and any(x in title for x in ['optical','fusion','shoreline','waterline','coastline','beach']):
  return ('Observation radar et extraction de la ligne d’eau','À examiner pour caractériser la ligne détectée par Sentinel‑1, les effets du prétraitement, de la polarisation, de l’angle d’incidence, de l’état de mer et des ouvrages. Idée pour le projet : estimer un biais radar–optique par type de plage et le propager comme incertitude, plutôt que traiter les deux lignes comme équivalentes.','Vérifier le mode GRD/SLC, la résolution effective, la géométrie orbitale, les conditions de vent et de vagues, la définition de la référence et le nombre de dates de validation.')
 if any(x in title for x in ['fusion','multi-sensor','multisensor','optical and radar','sar-optical','cloud contaminated']):
  return ('Fusion radar–optique et manque d’observations','À examiner pour voir comment une observation radar est appariée à une observation optique et comment sont gérés les dates non simultanées et les classes de pixels mixtes. Idée à tester : quantifier si l’ajout de Sentinel‑1 réduit les intervalles sans observation pendant les épisodes, puis vérifier si ce gain change l’amplitude estimée du déplacement.','Ne pas confondre meilleure couverture temporelle et meilleure exactitude. Relever le décalage temporel des paires, les erreurs de co‑enregistrement, les règles de fusion et les cas où la mer agitée dégrade le radar.')
 if any(x in title for x in ['storm','post-storm','recovery','extreme wave','event response','erosion event']):
  return ('Réponse événementielle et récupération','À examiner pour définir les états avant/après, la chronologie de réponse et la manière de traiter les tempêtes rapprochées. Idée pour le projet : comparer les trajectoires estimées avec optique seule et avec radar plus optique; ne pas inférer de volume ou de flux à partir des waterlines seules.','Vérifier le nombre d’événements indépendants, l’intervalle entre acquisitions, la durée d’observation après l’événement, les critères de sélection des tempêtes et la gestion de la saisonnalité.')
 if any(x in title for x in ['uncertainty','accuracy','validation','error','benchmark','bias']):
  return ('Exactitude, incertitude et validation','À examiner pour séparer biais, dispersion et limites de la référence terrain. Idée à reprendre sous réserve : conserver des incertitudes distinctes par capteur et tester leur variation avec l’état de mer, la pente et le type de plage.','Relever la résolution, le plan de validation, l’indépendance de la référence, les métriques, le support temporel et si l’incertitude de marée/runup est réellement propagée.')
 if any(x in title for x in ['wave climate','wave forcing','wave direction','hydrodynamic','wave storm']):
  return ('Forçage de houle et conditions côtières','À examiner pour la définition des événements, leur durée, leur direction et l’échelle du modèle de vagues. Idée pour le projet : apparier le forçage régional aux dates exactes d’acquisition et le traiter comme covariable, non comme mesure au déferlement.','Vérifier le produit, sa résolution et sa validation locale; distinguer hauteur significative, direction, période, surcote, setup et runup.')
 if any(x in title for x in ['shoreline','waterline','coastline','beach width','satellite','remote sensing','beach','coastline','coastal morpholog','coastal change']):
  return ('Indicateurs côtiers dérivés des satellites','À examiner pour la définition de la ligne, les unités spatiales d’analyse et les critères d’exclusion. Idée pour le projet : utiliser des transects fixes et comparer les résultats par compartiment sans interpolation des dates manquantes.','Vérifier l’indicateur exact (waterline ou shoreline), la résolution, les seuils/classifications, le contrôle visuel, la marée et l’échelle temporelle des conclusions.')
 return ('Contexte morphologique côtier','Cette référence peut informer la stratification des sites et l’interprétation des différences entre plages. Son rôle dans l’analyse capteur–tempête doit être confirmé après lecture du texte intégral.','Confirmer la forme côtière, le type de côte, la variable analysée, la période et la portée de la comparaison avant de l’utiliser comme preuve.')

def add_hyperlink(p,text,url):
 rid=p.part.relate_to(url,'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink',is_external=True)
 h=OxmlElement('w:hyperlink');h.set(qn('r:id'),rid);r=OxmlElement('w:r');pr=OxmlElement('w:rPr');c=OxmlElement('w:color');c.set(qn('w:val'),'0563C1');pr.append(c);u=OxmlElement('w:u');u.set(qn('w:val'),'single');pr.append(u);r.append(pr);tx=OxmlElement('w:t');tx.text=text;r.append(tx);h.append(r);p._p.append(h)
def setup(doc):
 sec=doc.sections[0];sec.page_width=Inches(8.5);sec.page_height=Inches(11);sec.top_margin=Inches(1);sec.bottom_margin=Inches(1);sec.left_margin=Inches(1);sec.right_margin=Inches(1)
 normal=doc.styles['Normal'];normal.font.name='Times New Roman';normal.font.size=Pt(12);normal.font.color.rgb=RGBColor(0,0,0);normal.paragraph_format.space_after=Pt(4);normal.paragraph_format.line_spacing=1.05
 st=doc.styles['Title'];st.font.name='Times New Roman';st.font.size=Pt(16);st.font.bold=True;st.font.color.rgb=RGBColor(0,0,0);st.paragraph_format.space_after=Pt(4)
 # Remove the built-in Word Title paragraph rule so the heading stays plain black.
 ppr=st._element.get_or_add_pPr();bdr=ppr.find(qn('w:pBdr'))
 if bdr is not None:ppr.remove(bdr)
 for nm in ['Heading 1','Heading 2']:
  s=doc.styles[nm];s.font.name='Times New Roman';s.font.size=Pt(12);s.font.bold=True;s.font.color.rgb=RGBColor(0,0,0);s.paragraph_format.space_before=Pt(5);s.paragraph_format.space_after=Pt(2)
def short_excerpt(text,limit=20):
 words=re.findall(r'\S+',text or '')
 return ' '.join(words[:limit]) + ('…' if len(words)>limit else '')
def main():
 with CAT.open(newline='',encoding='utf-8-sig') as f: rows=list(csv.DictReader(f))
 index=[]
 for i,r in enumerate(rows,1):
  pdf=ROOT/r['pdf_path']
  if not pdf.exists() or pdf.stat().st_size<12000 or pdf.open('rb').read(5)!=b'%PDF-':raise SystemExit(f'PDF invalid: {pdf}')
  reader=PdfReader(str(pdf));pages=len(reader.pages)
  try: first=(reader.pages[0].extract_text() or '')[:5000]
  except Exception:first=''
  title_words={x.lower() for x in re.findall(r'[A-Za-z]{4,}',r['title'])}
  first_words={x.lower() for x in re.findall(r'[A-Za-z]{4,}',first)}
  title_match=sum(w in first_words for w in title_words)/max(1,len(title_words))
  # Some repository PDFs extract title characters with embedded spaces.
  # If ordinary token matching fails, compare compact alphanumeric strings.
  if title_match < 0.5:
   compact_title=re.sub(r'[^a-z0-9]','',r['title'].lower())
   compact_first=re.sub(r'[^a-z0-9]','',first.lower())
   if compact_title and compact_title in compact_first: title_match=1.0
   elif compact_title:
    prefix=compact_first[:max(180,len(compact_title)+12)]
    best=0.0
    for width in range(max(1,len(compact_title)-5),len(compact_title)+6):
     for start in range(max(1,min(100,len(prefix)-width+1))):
      best=max(best,SequenceMatcher(None,compact_title,prefix[start:start+width]).ratio())
    if best>=0.85: title_match=best
  tags=[x for x in ['Sentinel-1','Sentinel-2','Landsat','SAR','LiDAR','UAV','XBeach','CoastSat','NDWI','waterline','transect','storm','recovery','wave','bootstrap','uncertainty'] if x.lower() in (r['abstract'] or '').lower()]
  theme,idea,caveat=guide(r);level=relevance(r);digest=hashlib.sha256(pdf.read_bytes()).hexdigest()
  doc=Document();setup(doc)
  p=doc.add_paragraph(style='Title');p.add_run(f"Fiche {i:02d}. {r['title']}")
  p=doc.add_paragraph();p.paragraph_format.space_after=Pt(2);rr=p.add_run(f"{r['year']}, {r['journal']}, {level}");rr.bold=True
  p=doc.add_paragraph();p.paragraph_format.space_after=Pt(2);p.add_run('Auteurs : '+r['authors'])
  p=doc.add_paragraph();p.paragraph_format.space_after=Pt(2);p.add_run('DOI : ');add_hyperlink(p,r['doi'],f"https://doi.org/{r['doi']}")
  p=doc.add_paragraph();p.paragraph_format.space_after=Pt(2);p.add_run('PDF local : ');add_hyperlink(p,pdf.name,pdf.resolve().as_uri());p.add_run(f". {pages} pages, {pdf.stat().st_size/1e6:.1f} MB.")
  p=doc.add_paragraph();p.paragraph_format.space_after=Pt(4);p.add_run(f"Contrôle technique : titre concordant avec la première page à {title_match:.0%}; empreinte SHA-256 {digest[:16]}…")
  doc.add_heading('Objet à confirmer dans l’article',level=2)
  doc.add_paragraph(f"Le titre et le résumé indexé par OpenAlex rattachent cette étude à « {theme.lower()} ». L’extrait public ci-dessous est limité à 20 mots; il sert à orienter la lecture, pas à remplacer l’article intégral.")
  q=doc.add_paragraph();q.paragraph_format.left_indent=Inches(.18);q.paragraph_format.right_indent=Inches(.15);rq=q.add_run('“'+short_excerpt(r['abstract'])+'”');rq.italic=True
  doc.add_heading('Piste pour le projet',level=2)
  doc.add_paragraph('Piste à examiner, non résultat attribué aux auteurs : '+idea)
  doc.add_heading('À relever avant de citer',level=2)
  doc.add_paragraph('Mots-clés de la notice : '+(', '.join(tags) if tags else 'à relever dans le PDF')+'. Vérifier les données, le site et la période, la méthode, les métriques, la validation indépendante et les limites de transfert.')
  doc.add_heading('Note après lecture intégrale',level=2)
  doc.add_paragraph('Résultats exacts et pages; méthode à retenir; limite; idée formulée avec vos mots; emplacement de la citation dans le manuscrit.')
  p=doc.add_paragraph();p.paragraph_format.space_before=Pt(2);x=p.add_run('Statut : prélecture fondée sur le titre et le résumé public; lecture intégrale à compléter avant toute citation précise.');x.bold=True
  fname=OUT/f'Ref_{i:02d}_{re.sub(r"[^A-Za-z0-9]+","_",r["doi"])[-24:]}.docx';doc.save(fname)
  index.append({'reference_number':i,'doi':r['doi'],'title':r['title'],'year':r['year'],'journal':r['journal'],'priority':level,'topic':theme,'pdf_path':r['pdf_path'],'word_note_path':fname.relative_to(ROOT).as_posix(),'pdf_pages':pages,'first_page_title_word_overlap':f'{title_match:.3f}','sha256':digest,'note_status':'prelecture; verify full text before citing'})
 with (ROOT/'References/Catalog/reference_note_index.csv').open('w',newline='',encoding='utf-8-sig') as f:w=csv.DictWriter(f,fieldnames=list(index[0]));w.writeheader();w.writerows(index)
 print(f'Word notes: {len(index)}; PDFs parseable: {sum(x["pdf_pages"]>0 for x in index)}; central references: {sum(x["priority"]=="Référence centrale" for x in index)}; complementary context: {sum(x["priority"]!="Référence centrale" for x in index)}')
 print('Notes folder:',OUT);print('Index:',ROOT/'References/Catalog/reference_note_index.csv')
if __name__=='__main__':main()
