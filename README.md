# Agadir SAR–Optical Storm Shoreline Study

Reproducible data, scripts, manifests and analysis outputs for a multi-event study of optical waterline observability at Anza, Agadir, Morocco, with regional wave and sea-level context.

## Authors

Amine Bouhadi¹*, Lamiae Khali Issa¹, Ahmed Raissouni¹ and Abdelkrim El Arrim¹  
¹ Marine Environment and Natural Hazards Research Team, Faculty of Sciences and Techniques of Tangier, Abdelmalek Essaadi University, Morocco  
Corresponding author: [amine.bouhadi@etu.uae.ac.ma](mailto:amine.bouhadi@etu.uae.ac.ma) · [ORCID 0009-0001-1446-1575](https://orcid.org/0009-0001-1446-1575)

## Study status and interpretation

The current multi-event analysis screens seasonal 95th-percentile wave events and evaluates which events have usable pre/post Sentinel-2 candidate waterlines. Of 185 initial event candidates, 119 met the scene-catalogue cohort rule, 36 pairs passed the visual scene review, and 33 had common candidate positions for paired analysis. The median candidate displacement was 10 m, with event-level medians from −57.5 to 105 m and a median image gap of 5 days.

Candidate displacement had a strong rank association with change in the regional IBI sea-surface-height anomaly (Spearman ρ = 0.930; conditional event-bootstrap 95% interval 0.820–0.971), while the unadjusted association with change in significant wave height was weak (ρ = 0.035). These are conditional observational diagnostics. They do not validate shoreline retreat/accretion, establish a causal storm effect, provide a local tide-gauge or vertical-datum correction, or estimate sediment flux.

The repository also contains exploratory SAR processing outputs. SAR and optical candidate lines remain separate; the exploratory SAR results are not treated as validated waterlines or merged into the manuscript analysis.

## Repository contents

- `Scripts/` — scene inventory, download, QA, candidate extraction, event pairing, sensitivity and reporting scripts.
- `Data/Manifests/` — scene catalogues, selection tables, visual decisions and download records.
- `Data/Raw/` — source and AOI-subset Sentinel-1/Sentinel-2 assets and IBI wave/SSH NetCDF subsets.
- `Data/Processed/` — intermediate rasters and derived spatial data, when produced.
- `Results/Tables/` — analysis and audit tables.
- `Results/Figures/` — publication-style figures.
- `Results/QC/` — visual-review panels, scene audits and diagnostic reports.
- `config.json`, `requirements.txt`, `PIPELINE_POWERSHELL_FR.md` — settings, Python dependencies and the ordered PowerShell workflow.
- `Scripts/99_build_payload_manifest.py` — regenerates the SHA-256 inventory for the repository payload.

Literature PDFs, manuscript/submission files, credentials, local QA caches and temporary files are intentionally excluded from this repository.

## Clone and restore the data

Binary raster, NetCDF, GeoPackage, image and PDF files use Git LFS. Install Git LFS before cloning or run `git lfs pull` after cloning to retrieve the full data and output files. The current working set is approximately 1.2 GB; the exact size may change as new scenes or results are added.

```powershell
git lfs install
git clone <repository-url>
Set-Location .\agadir-sar-optical-storm-shoreline-study
git lfs pull
py -3.11 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r .\requirements.txt
& ".\.venv\Scripts\python.exe" .\Scripts\00_preflight.py
```

Then follow `PIPELINE_POWERSHELL_FR.md` in sequence. Products already present under `Data/Raw/` can be audited without downloading them again. Commands that create or download new products are marked in that workflow; Copernicus Marine downloads require a configured account.

To refresh the file-integrity inventory after changing inputs or outputs, run `& ".\.venv\Scripts\python.exe" ".\Scripts\99_build_payload_manifest.py"`. The generated CSV is stored in `Data/Manifests/`.

## Data sources and attribution

- **Copernicus Sentinel-1 and Sentinel-2:** products from the Copernicus Sentinel missions. See the [Copernicus Sentinel data legal notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice) and [Copernicus Data Space terms](https://dataspace.copernicus.eu/terms-and-conditions). Source products and acquisition identifiers are recorded in `Data/Manifests/`.
- **IBI multi-year wave reanalysis:** dataset `cmems_mod_ibi_wav_my_0.027deg_PT1H-i`, product DOI [10.48670/moi-00030](https://doi.org/10.48670/moi-00030).
- **IBI hourly sea-surface height:** dataset `cmems_mod_ibi_phy-ssh_my_0.027deg_PT1H-m`, product DOI [10.48670/moi-00029](https://doi.org/10.48670/moi-00029).

For redistributed Copernicus Marine information, retain the source attribution and product DOIs required by the [current Copernicus Marine licence and citation guidance](https://help.marine.copernicus.eu/en/articles/4444611-citing-copernicus-marine-products-and-services): “E.U. Copernicus Marine Service Information; https://doi.org/10.48670/moi-00030; https://doi.org/10.48670/moi-00029”. Consult each source's current terms before reusing or redistributing its data.

## Reproducibility notes

The analysis uses a single coastal sector and a selected satellite acquisition record, not continuous shoreline observations. Sentinel-2 lines are optical waterline candidates; they are sensitive to water level, setup/runup, image timing, classification and spatial support. IBI is regional model context, not a local gauge. Bootstrap intervals are conditional on the selected events and candidate observations and do not encompass all measurement, model or selection uncertainty.
