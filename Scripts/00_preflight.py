from pathlib import Path
import importlib.util, json, shutil, sys
ROOT=Path(__file__).resolve().parents[1]
required=['requests','pandas','numpy','rasterio','pystac_client','docx','pypdf','xarray','netCDF4','copernicusmarine','skimage']
missing=[m for m in required if importlib.util.find_spec(m) is None]
for p in ['Data/Manifests','Data/Raw/Sentinel1','Data/Raw/Sentinel2','Data/Raw/Forcing','Data/Processed/Sentinel1','Data/Processed/Sentinel2','Data/Processed/Waterlines','References/PDF','References/Catalog','References/Notes_Word','Results/QC','Results/Tables','Results/Figures']:
 (ROOT/p).mkdir(parents=True,exist_ok=True)
cfg=json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig'))
free=shutil.disk_usage(ROOT).free/1e9
print('Préflight du projet SAR–optique, Anza–Agadir')
print('Dossier:',ROOT)
print('Emprise initiale:',cfg['sites'][0]['bbox_wgs84'])
print(f'Espace libre: {free:.1f} Go')
if missing:
 print('Modules manquants:',', '.join(missing));raise SystemExit('Installer requirements.txt puis relancer ce préflight.')
print(f'{len(required)} dépendances disponibles.')
print('Dossiers prêts; aucune image, aucun forçage et aucun résultat source modifiés.')
