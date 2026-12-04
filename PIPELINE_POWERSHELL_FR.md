# Commandes PowerShell — étude SAR/optique des réponses aux tempêtes

Exécute ce pipeline depuis le dossier racine du clone (celui qui contient `Scripts`, `Data` et `config.json`). Les chemins des étapes sont relatifs à ce dossier; les fichiers binaires suivis avec Git LFS doivent d’abord être récupérés avec `git lfs pull`. Les étapes de téléchargement peuvent être relancées selon les indications de chaque section.

## 1. Préparer l’environnement

```powershell
# Ouvre PowerShell dans le dossier racine du clone avant de poursuivre.
$ProjectRoot = (Get-Location).Path
if (-not (Test-Path (Join-Path $ProjectRoot "Scripts\00_preflight.py"))) { throw "Ouvre PowerShell dans le dossier racine du projet." }
Set-Location $ProjectRoot
if (-not (Test-Path ".\.venv\Scripts\python.exe")) { py -3.11 -m venv .venv }
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r ".\requirements.txt"
& ".\.venv\Scripts\python.exe" ".\Scripts\00_preflight.py"
```

## 2. Chercher et télécharger les références ouvertes

La collecte bibliographique est facultative et n’est pas nécessaire pour reproduire les analyses. Le dossier `References/` et les PDF/articles sont exclus du dépôt. Les deux scripts ci-dessous régénèrent localement un inventaire OpenAlex et des fiches de prélecture; ils nécessitent un accès Internet et ne sont pas des entrées de l’analyse événementielle.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\01_collect_open_access_references.py" --target 75 --per-query 80 --year-min 2000 --download
& ".\.venv\Scripts\python.exe" ".\Scripts\02_make_reference_notes.py"
```

Si moins de 75 PDF complets sont accessibles après la première exécution, le script indique le nombre obtenu. Relancer la même commande pour réessayer les liens ouverts; le catalogue précise les références manquantes. Ne citer aucun résultat avant de vérifier le texte intégral et les métadonnées.

## 3. Inventorier Sentinel‑1 et Sentinel‑2 (lecture seule)

L’emprise initiale est Anza–Agadir. Les géométries Ras El Ma–Ras Kebdana et du troisième site sont volontairement laissées à confirmer avant inventaire.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\03_catalog_sar_optical_scenes.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\04_pair_sensor_scenes.py" --max-hours 24
```

Ouvre `Data\Manifests\candidate_sites.csv`, `sar_optical_scene_catalog.csv` et `sar_optical_nearest_pairs.csv`. Vérifie d’abord que les paires couvrent plusieurs saisons, états de mer et géométries orbitales. Les scènes S1/S2 proches de 24 h ne sont pas simultanées : les waterlines ne doivent pas encore être fusionnées.

## 4. Auditer l’appui temporel des paires

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\05_audit_sensor_pair_support.py"
```

Cette étape ne télécharge rien et ne sélectionne aucune ligne. Dans l’inventaire actuel, 826 paires sont à moins de 24 h; 206 sont le même jour et à moins de 6 h, avec un écart médian d’environ 4,6 h. Parmi ces 206, 146 ont une couverture nuageuse de tuile <=40 %. Ce pourcentage de tuile n’est pas un contrôle local : il faudra vérifier SCL et les pixels de la zone côtière. Le tableau de revue garde toutes les paires à <=6 h avec `selected_for_download=NO`.

## 5. Vérifier puis télécharger la houle régionale IBI

Le précontrôle récupère les dates de couverture courantes du catalogue IBI et les variables `VHM0`, `VTPK` et `VMDR`. L’aperçu actuel limite la période du projet au dernier horaire disponible, le 25 août 2026 à 23:00 UTC. Les valeurs IBI décrivent le forçage régional, pas la houle au déferlement.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\06_download_ibi_wave_forcing.py" --dry-run
& ".\.venv\Scripts\python.exe" ".\Scripts\06_download_ibi_wave_forcing.py" --download
& ".\.venv\Scripts\python.exe" ".\Scripts\07_audit_ibi_wave_forcing.py"
```

Le téléchargement exige un compte Copernicus Marine actif. Si nécessaire, connecte-le une fois avec `& ".\.venv\Scripts\copernicusmarine.exe" login`. Le précontrôle ne télécharge rien et limite les dates à la couverture courante du catalogue. Vérifie son emprise et sa taille avant de passer à `--download`.

## 6. Détecter et vérifier les épisodes de forte houle

Le seuil principal est le 95e percentile saisonnier de `VHM0`; les percentiles 90 et 97,5, la seconde cellule de houle et plusieurs durées de séparation évaluent la sensibilité. Les événements sont des candidats de forçage régional, pas des impacts mesurés.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\08_identify_storm_events.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\09_prepare_storm_event_review.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\10_build_storm_scene_shortlist.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\11_make_event_pilot_selection.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\14_make_storm_event_diagnostics.py"
```

Résultats actuels : 185 candidats P95, dont 157 encadrés par au moins une acquisition S1 et S2 avant et après dans un intervalle de sept jours; 62 respectent un intervalle de trois jours. La table de sensibilité donne le nombre d’événements pour des séparations de 24, 48, 72, 96 et 120 heures. Les 12 événements pilotes (un par année, pic le plus élevé au-dessus du seuil P95 parmi ceux qui ont l’appui requis) servent uniquement à vérifier le traitement et le QA; ils ne forment pas l’échantillon final d’inférence.

## 7. Prévisualiser et télécharger les images du pilote

Le fichier `Results\Tables\Storm_Events\storm_event_pilot_scene_selection.csv` contient 48 produits uniques, 24 S1 et 24 S2, avec une acquisition avant et une après chacun des 12 événements pilotes. `selected_for_download=YES` constitue une sélection technique, pas une conclusion sur la qualité des images ni sur un effet des événements sur le rivage.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\12_download_reviewed_event_scenes.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\12_download_reviewed_event_scenes.py" --download
& ".\.venv\Scripts\python.exe" ".\Scripts\13_audit_downloaded_event_assets.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\16_audit_s1_source_gcps.py"
```

La première commande affiche les produits et actifs COG sans télécharger. La deuxième découpe l’emprise en vrais GeoTIFF géoréférencés (EPSG:32629). La troisième vérifie la lisibilité, le CRS, la transformation affine, les étiquettes de provenance et la méthode de transfert des pixels. Elle ne remplace pas la vérification visuelle.

Les anciennes sorties Sentinel‑2 sans balise de transfert direct sont automatiquement remplacées par une lecture de la fenêtre COG source et une écriture GeoTIFF. Ne réutilise pas les anciennes sorties JPEG2000 renommées `.tif`.

Après l’audit complet, crée les planches de revue visuelle. Une page regroupe les scènes optiques et radar avant/après le pic de houle pour un événement. Le script ne trace pas de shoreline et ne décide rien automatiquement.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\15_make_event_scene_qa.py"
```

**État du pilote (2 décembre 2026).** Les 48 produits sont complets : 216/216 actifs sont lisibles et géoréférencés, leurs balises correspondent au capteur et au produit, et aucune erreur ne reste dans le dernier transfert. Les 168 actifs S2 portent la balise de lecture directe de la fenêtre COG source; neuf comparaisons pixel à pixel (trois dates, B03, B11 et SCL) ont donné une égalité exacte. Les 48 actifs S1 conservés ont aussi passé l’audit de géoréférencement. Ces neuf vérifications sont un échantillonnage, pas un contrôle pixel à pixel de chaque actif.

Le journal contenant les 48 erreurs `CRSError` provenait d’une exécution antérieure et est archivé dans `Results\Tables\Storm_Events\event_scene_download_failures_previous_20261202.txt`. Les 24 COG S1 d’origine ont chacun 210–231 GCP en EPSG:4326 couvrant l’AOI; le contrôle détaillé est produit par le script 16. Le fichier `event_scene_download_failures.txt` reflète maintenant le dernier transfert réussi. Le script 12 actualise ce statut à chaque exécution pour éviter une liste d’erreurs obsolète après une reprise réussie.

Le PDF de QA contient 12 pages. Une première revue des nouvelles planches a classé 35 rôles-scènes comme candidats (24 S1 et 11 S2) et 13 rôles S2 comme non exploitables à cause des nuages, de la couverture côtière ou d’une incohérence SCL/RVB. Les décisions sont inscrites dans `event_scene_visual_review_template.csv` et leur décompte dans `event_scene_visual_review_decision_summary.csv`. Une incohérence importante est conservée explicitement : la scène S2 post-événement de E0602 est visuellement différente de l’image RVB attendue, tandis que sa SCL classe toute l’AOI en nuage élevé; elle est donc rejetée.

Les premières décisions, prises sur des GeoTIFF S2 dont les pixels n’étaient pas fidèles aux COG sources, ont été invalidées et conservées pour traçabilité dans `event_scene_visual_review_first_pass_invalidated.csv`. Ne pas les réutiliser. Les décisions actuelles sont un tri visuel préliminaire, pas une validation indépendante de waterline ou de géolocalisation. Les niveaux d’affichage SAR sont étirés indépendamment par scène et ne permettent pas de comparer une intensité calibrée. Ouvre le PDF actualisé avant toute analyse quantitative.

Le catalogue fournit des chemins S3 du Data Space. Le téléchargement exige des clés S3 spécifiques au Copernicus Data Space, distinctes des identifiants Copernicus Marine. Crée les clés sur `https://eodata-s3keysmanager.dataspace.copernicus.eu/` et configure-les localement dans `%USERPROFILE%\.aws\credentials` sous `[default]` (`aws_access_key_id` et `aws_secret_access_key`). Ne les enregistre pas dans le dossier du projet et ne les partage pas dans le chat. Le script contrôle l’accès avant d’écrire le premier fichier et s’arrête si la connexion échoue.

## 8. Étapes après le téléchargement du pilote

Après l’audit des fichiers, les étapes suivantes sont le contrôle des bandes et des masques nuageux à l’échelle locale, la génération de quicklooks, la revue des scènes, puis l’extraction indépendante des waterlines optiques et radar. Il faudra apparier les waterlines en conservant le décalage temporel, la marée, la géométrie radar et les incertitudes de classification. Les scènes SAR et optiques acquises à plusieurs heures d’écart ne sont pas des observations simultanées.

Le résultat visé est une position de waterline avec incertitude. Une position de ligne d’eau ne suffit pas à estimer un volume ou un flux sédimentaire. Les autres sites restent exclus jusqu’à confirmation de leurs emprises et de leur support d’images.

La figure de diagnostic est enregistrée dans `Results\Figures\Storm_Events`; elle résume le forçage régional, la sensibilité de la règle d’événement et la disponibilité du catalogue. Elle ne représente aucune réponse observée du rivage.

## 9. Extension des scènes, candidats optiques et audit des candidats SAR

Les commandes ci-dessous reproduisent l’extension du pilote. La revue visuelle des nouvelles scènes S2 est conservée dans `Results\QC\Event_Scenes\Expanded_S2_Visual_Review\alternate_s2_visual_review_template.csv`. Les décisions `ACCEPT` et `REJECT` ont été examinées scène par scène; elles signifient seulement que la scène peut ou non alimenter l’extraction de candidats.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\17_expand_s2_event_candidates.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\12_download_reviewed_event_scenes.py" `
  --selection-file ".\Results\Tables\Storm_Events\storm_event_s2_expanded_download_selection.csv" `
  --download
& ".\.venv\Scripts\python.exe" ".\Scripts\13_audit_downloaded_event_assets.py" `
  --selection-file ".\Results\Tables\Storm_Events\storm_event_s2_expanded_download_selection.csv" `
  --output-dir ".\Results\QC\Event_Scenes\Expanded_S2_Asset_Audit"
& ".\.venv\Scripts\python.exe" ".\Scripts\18_make_alternate_s2_scene_qa.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\19_integrate_reviewed_s2_event_scenes.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\20_extract_s2_candidate_waterlines.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\21_audit_s2_candidate_method_agreement.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\22_s2_event_pre_post_candidate_displacement.py" --replicates 2000
& ".\.venv\Scripts\python.exe" ".\Scripts\23_s2_event_displacement_sensitivity.py" --replicates 500
```

Au dernier audit, les 120 produits (24 S1 et 96 S2) et leurs 720 actifs sont complets et lisibles. La série d’accord S2 produit des positions candidates pour 72 scènes; 11 des 12 événements ont un candidat pré et post. Les résultats de Script 22 sont des différences entre positions candidates acquises à des dates différentes; ils ne sont corrigés ni de la marée, ni du setup/runup, ni de la géolocalisation et n’établissent pas un effet causal. La sensibilité à la tolérance d’accord doit accompagner toute interprétation.

### Diagnostic Sentinel‑1

Le premier seuil Otsu non contraint n’a pas fourni une ligne suffisamment crédible : plusieurs scènes VV/VH divergent fortement et certains candidats sont à plusieurs centaines de mètres. Scripts 24–26 conservent ces résultats comme diagnostic; ils ne mesurent pas un recul ou une accrétion.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\24_extract_s1_candidate_waterlines.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\25_audit_s1_polarization_boundary_agreement.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\26_s1_event_pre_post_candidate_displacement.py" --replicates 2000
& ".\.venv\Scripts\python.exe" ".\Scripts\27_extract_s1_corridor_gradient_candidates.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\28_s1_event_displacement_corridor_sensitivity.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\29_match_event_scenes_to_ibi_wave_context.py"
```

Script 27 est un essai de méthode : le consensus Sentinel‑2 multi-scène sert seulement à définir une bande de recherche, pas une référence indépendante. Il sélectionne, pour VV et VH séparément, le plus fort contraste d’intensité source orienté vers l’est dans des demi-largeurs de 100, 200, 400 et 800 m. Les actifs ne sont pas calibrés ici en sigma0/gamma0. Le PDF `Results\QC\Event_Scenes\S1_Corridor_Gradient_Candidates\Figure_S1_corridor_gradient_candidate_QA.pdf` présente les 24 rôles-scènes.

Script 28 apparie les candidats pré/post par ligne et par blocs d’environ 250 m le long du rivage, puis calcule 2 000 rééchantillonnages. Les médianes sur les 12 événements restent proches de zéro pour les bandes étroites, tandis que plusieurs valeurs événementielles s’écartent jusqu’à environ 470 m lorsque la bande atteint 800 m. Le résultat dépend de la largeur de recherche et varie entre VV et VH. Cette instabilité interdit d’utiliser la série actuelle comme estimation SAR autonome de réponse aux tempêtes. Les intervalles bootstrap ne décrivent que l’échantillonnage spatial conditionnel des candidats.

Avant une analyse de récupération ou une comparaison causale, l’extraction SAR doit être validée par une référence indépendante ou une validation de terrain. Sans cette validation, conserver la branche S1 comme audit de faisabilité et présenter les candidats optiques avec leurs incertitudes temporelles et de marée explicites.

Script 29 apparie chaque scène acceptée disposant de candidats aux valeurs horaires IBI `VHM0`, `VTPK` et `VMDR`, aux deux cellules de houle les plus proches du centre de l’emprise. L’écart entre l’heure d’acquisition et l’heure IBI la plus proche reste entre −25,4 et +23,4 minutes. Les 96 rôles-scènes (24 S1 et 72 S2) ont des valeurs `VHM0` finies au nœud le plus proche; la différence médiane absolue de `VHM0` entre les deux cellules est de 0,08 m. Le tableau pré/post contient 12 paires S1 et 11 paires S2. Ces covariables décrivent l’état de mer régional à l’acquisition; elles ne fournissent ni marée, ni setup/runup, ni correction géométrique de la ligne d’eau.

Les fichiers sont `Results\Tables\Storm_Events\Scene_Wave_Context\accepted_scene_ibi_wave_nearest_hour_two_nodes.csv`, `event_prepost_wave_context.csv` et `Figure_scene_acquisition_wave_context.pdf`. Le nœud de houle le plus proche se trouve à environ 1 km du centre de l’emprise. Les valeurs sont extraites à l’heure entière et sans interpolation spatiale ou temporelle.

### Contexte de niveau marin régional et appariement conjoint

Le script 30 télécharge le champ horaire IBI `zos` uniquement pour la période des scènes acceptées, avec une emprise élargie afin de conserver les cellules marines voisines. La commande sans option lance un contrôle préalable; `--download` réalise ensuite le transfert. Le script 31 vérifie la couverture temporelle, la proportion de valeurs valides, les cellules marines et leur distance, puis calcule des anomalies relatives à la moyenne de la période téléchargée. Ces anomalies servent au contexte temporel uniquement. Le champ est une hauteur de surface de mer modélisée au-dessus du géoïde, pas une observation de marégraphe; il ne fournit ni rattachement vertical local, ni correction de waterline.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\30_download_ibi_hourly_ssh_scene_window.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\30_download_ibi_hourly_ssh_scene_window.py" --download
& ".\.venv\Scripts\python.exe" ".\Scripts\31_audit_ibi_ssh_scene_matchups.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\32_joint_event_context_diagnostic.py"
```

Script 32 apparie strictement les 11 déplacements Sentinel‑2 pré/post aux mêmes identifiants de scènes dans les tables de houle et de SSH. Il produit une table par événement, des associations de Spearman descriptives et une figure anglaise à deux panneaux. L’association displacement–SSH est élevée (ρ ≈ 0,95), mais elle provient de seulement 11 paires étalées sur plusieurs années; elle peut refléter une confusion temporelle entre le niveau modélisé et les déplacements candidats. Aucun p-value, modèle causal, correction de position ou effet de tempête n’est estimé. Les acquisitions pré/post sont séparées de 5 à 20 jours (médiane 10 jours), de sorte que ce résultat ne mesure pas une réponse instantanée à la tempête.

Les sorties sont dans `Results\Tables\Storm_Events\Scene_SeaLevel_Context` et `Results\Tables\Storm_Events\Joint_Event_Context`. La figure `Figure_s2_displacement_wave_ssh_context.pdf` doit être interprétée comme un diagnostic de confusion potentielle, et non comme une nouvelle estimation du déplacement côtier.

### Cohorte Sentinel‑2 multiévénementielle au-delà du pilote

Le diagnostic du pilote (11 paires S2) montre que la différence optique peut varier avec l’anomalie de niveau marin modélisée. Pour augmenter le nombre d’événements sans confondre les scènes disponibles et les observations valides, Script 33 applique un filtre de catalogue explicite : épisode P95 avec au moins 6 heures au-dessus du seuil et une scène S2 avant le début et une après la fin, chacune à 72 heures au plus de sa limite. Le résultat est un inventaire de transfert technique, pas une validation de scène ni une preuve d’impact.

```powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\33_build_multievent_s2_download_selection.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\12_download_reviewed_event_scenes.py" `
  --selection-file ".\Data\Manifests\s2_multievent_6h_3d_download_selection.csv"
& ".\.venv\Scripts\python.exe" ".\Scripts\12_download_reviewed_event_scenes.py" `
  --selection-file ".\Data\Manifests\s2_multievent_6h_3d_download_selection.csv" `
  --download
& ".\.venv\Scripts\python.exe" ".\Scripts\13_audit_downloaded_event_assets.py" `
  --selection-file ".\Data\Manifests\s2_multievent_6h_3d_download_selection.csv" `
  --output-dir ".\Results\QC\Event_Scenes\MultiEvent_S2_Asset_Audit"
```

Le précontrôle donne 119 événements éligibles, 234 produits S2 uniques, 238 lignes événement-rôle et 1 638 actifs COG à lire. Quatre produits sont partagés par plusieurs rôles événementiels; les scènes répétées ne sont pas des observations indépendantes. Les actifs déjà présents et correctement validés sont réutilisés. Après le transfert et l’audit, il faudra construire des planches QA couvrant les nouvelles scènes, puis accepter ou rejeter chaque ligne candidate. Ne pas lancer l’estimation d’un effet ou d’une récupération avant ce contrôle et avant le traitement de la confusion par niveau marin.

## 10. Revue, consensus interméthodes et comparaison multiévénementielle

Après l’audit des actifs de la cohorte (scripts 12–13), la revue visuelle préliminaire des 234 produits et l’intégration des décisions ont été exécutées. Les scripts ci-dessous reproduisent l’extraction de lignes candidates, l’accord interméthodes puis les comparaisons pré/post et leur sensibilité.

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\35_record_multievent_s2_visual_review.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\36_integrate_multievent_s2_visual_review.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\37_extract_multievent_s2_candidate_waterlines.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\38_audit_multievent_s2_method_agreement.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\39_multievent_s2_pre_post_displacement.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\40_multievent_s2_displacement_sensitivity.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\41_make_multievent_s2_sensitivity_figure.py"
~~~

Le script 35 enregistre un tri visuel initial des scènes à partir des planches RGB/SCL. Ce tri est documenté comme une décision de premier passage assistée; l’analyste doit le confirmer scène par scène avant publication. L’acceptation donne une admissibilité à l’extraction, pas une validation de waterline.

Le script 37 produit, pour chaque acquisition, des transitions NDWI > 0, NDWI au seuil Otsu et eau SCL, ainsi que le PDF Figure_S2_candidate_waterlines_QA.pdf. Les 129 pages ont été parcourues visuellement; le compte rendu est multievent_s2_candidate_visual_QA_notes_FR.txt. Les divergences interméthodes sont conservées. Le script 38 crée une position consensus uniquement si au moins deux méthodes sont à 30 m ou moins sur une même ligne; un segment nécessite au moins huit lignes et ne franchit pas plus de deux lignes manquantes. Il publie aussi la sensibilité aux tolérances 10, 20, 30, 50 et 100 m.

Le script 39 choisit, pour chaque événement et pour chaque rôle pré/post, la scène consensus la plus proche de la limite d’événement, puis ne compare que les lignes de balayage communes aux deux scènes. Les intervalles bootstrap rééchantillonnent les blocs le long du rivage de 250 m; ils décrivent seulement l’incertitude spatiale conditionnelle à ces scènes et à ce consensus. Le script 40 fait varier la tolérance interméthodes et les largeurs de blocs. Le script 41 dessine une figure à deux panneaux à partir des sorties sauvegardées.

Résultats du traitement courant : 129 produits examinés pour extraction, consensus pour 123 scènes, et paires pré/post consensus pour 33/119 événements. À 30 m, la médiane des déplacements événementiels est 10 m, avec de fortes différences entre événements. Les acquisitions sont séparées dans le temps et la différence de waterline mélange réponse éventuelle, niveaux d’eau, setup/runup, géolocalisation, écume et classification. Ces sorties sont des comparaisons descriptives de candidats optiques; elles ne valident pas une ligne de côte, n’estiment pas un recul long terme et ne démontrent pas un effet causal des tempêtes. N’interprétez jamais les 86 événements sans paire comme une absence d’impact.

## 11. Mise en contexte des différences optiques avec SSH et houle IBI

Après le script 39, exécuter l’appariement horaire, le diagnostic de robustesse, puis la synthèse des résultats. Le script 42 apparie les scènes aux champs IBI; le script 43 examine la stabilité de l’association en retirant un événement à la fois, en contrôlant plusieurs cellules et en rééchantillonnant les événements; le script 44 consolide les tables déjà enregistrées sans réajuster de modèle.

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\42_multievent_s2_wave_ssh_context.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\43_multievent_ssh_association_robustness.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\44_finalize_multievent_s2_results.py"
~~~

Les sorties se trouvent dans Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Hydrodynamic_Context/. Dans l’exécution courante, 33 paires sur 33 ont un appariement IBI dans les 30 minutes. L’association de Spearman entre déplacement optique candidat et anomalie SSH relative est ρ = 0,930; l’intervalle bootstrap événementiel conditionnel à 5 000 répétitions est [0,820; 0,971]. Le retrait d’un événement à la fois donne ρ entre 0,923 et 0,944. Les relations à ΔVHM0 sont faibles dans les deux nœuds évalués.

Ces résultats identifient un confondement possible par le niveau d’eau, sans en mesurer la contribution. Les champs IBI ne remplacent pas un marégraphe, un datum vérifié ou une observation de runup; aucune correction de waterline n’est appliquée. L’intervalle bootstrap est conditionnel aux 33 événements, aux scènes appariées et au produit régional; il ne propage pas les erreurs d’extraction, de géolocalisation, de classification, de pente, de setup/runup ni de sélection. Décrire ces relations comme exploratoires et ne pas les interpréter comme validation, effet causal de tempête, recul/accrétion confirmé ou flux sédimentaire.

## 12. Audit d’attrition et de représentativité de l’échantillon

Exécuter cet audit après les scripts 36 et 39. Il compare le catalogue P95 complet aux étapes successives de support optique et ne réajuste aucun modèle.

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\45_audit_multievent_support_selection.py"
~~~

La figure, les tables par étape, saison et année, ainsi que la liste d’appartenance des événements sont enregistrées dans Results/Tables/Storm_Events/MultiEvent_Support_Selection_Audit/. Résultat courant : 185 événements dans l’inventaire P95, 119 dans la cohorte filtrée (durée minimale de 6 h et scènes pré/post), 36 avec paire visuellement retenue et 33 avec positions consensus. La médiane de VHM0 au pic augmente de 1,93 à 2,17 m entre l’inventaire et l’échantillon final; la durée médiane passe de 16 à 33 h. Une partie du premier écart est imposée par le filtre de cohorte. Traiter le reste comme un diagnostic descriptif de composition, sans en déduire une différence d’impact ni une correction du biais.


## 13. Sensibilité de rang partielle à SSH et au calendrier d’acquisition

Exécuter après les scripts 42–45. Le script 46 résidualise séparément les rangs du déplacement candidat et de ΔVHM0 par rapport aux rangs des covariables, puis calcule leur corrélation :

~~~text
rho_partial = corr(rank(displacement) - fitted_rank(displacement | covariates),
                   rank(delta_VHM0) - fitted_rank(delta_VHM0 | covariates))
~~~

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\46_partial_rank_wave_association_sensitivity.py"
~~~

Le tableau et la figure se trouvent sous Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Hydrodynamic_Context/Partial_Rank_Sensitivity/. Le résultat courant est ρ = 0,035 sans ajustement, 0,427 après contrôle du SSH, 0,479 après ajout de l’intervalle pré/post, et 0,458 après ajout de l’écart aux limites de l’événement. Les intervalles par bootstrap d’événements et les plages leave-one-event-out sont conditionnels à n = 33. Cette analyse montre une sensibilité de l’association au conditionnement; elle ne démontre pas un effet causal indépendant de la houle et ne constitue pas une correction physique de waterline.


## 14. Audit de l’axe utilisé pour les blocs spatiaux

Exécuter après la comparaison pré/post du script 39. Le script 47 vérifie que les northings des positions appariées suivent l’index des rangées de la grille raster à 10 m; il ne recalcule pas les déplacements.

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\47_audit_alongshore_block_axis.py"
~~~

L’audit courant trouve une pente médiane de −10,00 m par rangée, un R² minimal de 1,000000 et environ 25 rangées contiguës par bloc de 250 m. Cela confirme la cohérence géométrique de l’axe des blocs avec la géométrie de balayage utilisée par l’extracteur. Cette vérification ne constitue pas une validation de waterline et ne modifie pas les intervalles existants.

## 15. Revue comparative des scènes et sensibilité au support commun

Après les scripts 39–47, générer les planches pré/post et le registre de pré-tri visuel, puis calculer les associations avec des seuils progressifs de longueur de rivage commune. Les scripts 48 et 49 ne changent ni les décisions existantes, ni la sélection primaire, ni les waterlines.

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\48_make_multievent_prepost_qa_sheets.py"
& ".\.venv\Scripts\python.exe" ".\Scripts\49_audit_multievent_minimum_support_sensitivity.py" --replicates 5000
& ".\.venv\Scripts\python.exe" ".\Scripts\44_finalize_multievent_s2_results.py"
~~~

Les 66 scènes des 33 paires sont organisées en 11 planches dans Results/QC/MultiEvent_PrePost_Visual_Review/. Le registre signale 12 panneaux de 12 événements pour examen rapproché; ces drapeaux sont un pré-tri visuel, pas des décisions d’acceptation ou de rejet. Le cas E0639 (post-événement du 22 juin 2024) est prioritaire : la scène est fortement nuageuse et le support commun est limité à 90 m, soit 10 rangées.

Le script 49 recalcule les corrélations déplacement–anomalie SSH IBI et déplacement–ΔVHM0 avec des supports communs minimums de 0, 250, 500, 1 000, 2 000 et 3 000 m. Dans l’exécution courante, rho déplacement–SSH reste entre 0,925 et 0,944 pour les seuils de 250 à 3 000 m (n = 27–32); rho déplacement–ΔVHM0 reste proche de zéro. Les intervalles bootstrap par événement sont conditionnels. Ces seuils, choisis comme contrôles de robustesse après l’analyse principale, ne doivent pas remplacer la règle d’inclusion primaire. Les sorties sont sous Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Hydrodynamic_Context/Minimum_Support_Sensitivity/.

Le script 44 consolide ces résultats, le registre visuel, l’audit de sélection, la corrélation partielle et le contrôle de l’axe des blocs. Les décisions visuelles et l’inclusion principale restent à confirmer avant soumission.

## 16. Tableau et paragraphe de résultats pour le manuscrit

Après mise à jour des scripts 44–49, générer les éléments de rédaction en français à partir des tables et métadonnées sauvegardées. Le script 50 ne réajuste aucun modèle et n’altère aucune observation.

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\50_build_multievent_manuscript_results.py"
~~~

Les fichiers sont enregistrés dans Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Manuscript_Ready_FR/: tableau Markdown, paragraphe Results et légendes française et anglaise. Vérifier les valeurs et les notes de limites avant leur insertion au manuscrit.

## 17. Brouillon de discussion française avec figures et citations cliquables

Après le script 50, générer un premier brouillon de discussion à partir des résultats multiévénementiels existants. Le script 51 ne réajuste aucun modèle et ne modifie aucune observation; il place les figures existantes aux passages pertinents et insère les DOI dans le texte au voisinage de chaque idée citée.

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\51_build_multievent_discussion_draft.py"
~~~

Le brouillon est enregistré dans Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Manuscript_Ready_FR/Discussion_draft_FR.md. Il présente les waterlines comme candidats optiques, le SSH IBI comme contexte régional et les équations de déplacement comme décomposition conceptuelle non ajustée. Avant soumission, vérifier les décisions de revue visuelle, les pages exactes des sources et les limites de généralisation.

## 18. Registre de seconde revue visuelle des candidats

Le script 52 consigne l’examen individuel des panneaux signalés par le pré-tri visuel. Il documente les réserves d’écume, de nuages, de divergence de méthode ou de faible support, sans modifier les décisions formelles de scènes ni les résultats primaires.

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\52_record_candidate_QA_second_pass.py"
~~~

Le registre se trouve dans Results/QC/MultiEvent_PrePost_Visual_Review/candidate_QA_second_pass_assessment_FR.csv. E0639 n’a que 90 m de support commun; les analyses exigeant un support spatial robuste doivent s’appuyer sur la sensibilité à support minimal, sans substituer rétroactivement ce seuil à la définition primaire.
## 19. Conclusion française à partir des résultats multiévénementiels

Générer la conclusion après consolidation des résultats et de la discussion. Le script 53 ne réajuste aucun modèle et ne modifie aucune observation.

~~~powershell
& ".\.venv\Scripts\python.exe" ".\Scripts\53_build_multievent_conclusion_draft.py"
~~~

Le texte est enregistré dans Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Manuscript_Ready_FR/Conclusion_draft_FR.md. Il limite les conclusions aux déplacements optiques candidats et aux associations observées; il ne conclut pas à un recul, une accrétion ou un transport sédimentaire.
