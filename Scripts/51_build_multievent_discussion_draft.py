from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Results" / "Tables" / "Storm_Events" / "MultiEvent_S2_Optical_PrePost_Change" / "Manuscript_Ready_FR"
OUT.mkdir(parents=True, exist_ok=True)

CONTENT = r'''# Discussion — brouillon français

> **Statut éditorial.** Texte de discussion fondé sur les sorties sauvegardées au 4 décembre 2026. Il interprète les déplacements comme des différences de lignes d’eau optiques candidates; il ne les convertit pas en changements morphologiques validés. Les citations DOI sont insérées au voisinage de l’idée qu’elles étayent. Vérifier les pages exactes des articles et harmoniser la bibliographie avant soumission.

## 4. Discussion

### 4.1. Le déplacement optique observé n’est pas, à lui seul, un déplacement morphologique

Les 33 paires appariées montrent une dispersion de réponses dans les deux directions : la médiane des déplacements événementiels est de 10 m, tandis que l’étendue des médianes va de −57,5 à 105 m. Cette médiane proche de la résolution de 10 m rappelle que le signal central est du même ordre que le pixel utilisé pour extraire les waterlines; elle ne peut donc pas être assimilée à une tendance généralisée d’érosion ou d’accrétion. Les comparaisons de référence montrent que l’exactitude des lignes satellitaires varie selon le site, l’état de mer et la méthode, et qu’elle se dégrade sur les plages énergétiques à forte marée ([Vos et al. (2023)](https://doi.org/10.1038/s43247-023-01001-2)). Cette valeur de référence ne constitue toutefois pas une estimation d’erreur pour Anza.

Le produit observé est une limite optique instantanée entre eau et terre, et non un indicateur morphologique invariant. La confusion entre écume et eau est notamment documentée pour des méthodes utilisant le proche infrarouge, alors que le SWIR s’est montré plus robuste dans le cas étudié par [Pardo-Pascual et al. (2018)](https://doi.org/10.3390/rs10020326). Cette dépendance au capteur et au signal explique pourquoi le consensus entre méthodes et la revue visuelle réduisent certaines incohérences sans éliminer les effets de mousse, de turbidité, d’ombre, de géoréférencement ou d’état de plage.

Pour expliciter ce problème d’observation, le déplacement mesuré peut être décomposé conceptuellement comme suit :

\[
\Delta x_{\mathrm{obs}} \approx \Delta x_{\mathrm{morph}} + \frac{\Delta \eta_{\mathrm{rel}} + \Delta R_{\mathrm{wave}}}{\tan\beta} + \varepsilon_{\mathrm{class}} + \varepsilon_{\mathrm{geo}} + \varepsilon_{\mathrm{support}} .
\tag{1}
\]

Ici, \(\Delta x_{\mathrm{obs}}\) est le déplacement de la waterline candidate selon la normale au rivage; \(\Delta x_{\mathrm{morph}}\) désigne la composante morphologique recherchée; \(\Delta\eta_{\mathrm{rel}}\) est la variation du niveau marin relatif entre acquisitions; \(\Delta R_{\mathrm{wave}}\) regroupe les différences verticales associées au setup et au runup; \(\beta\) est l’angle local de la plage; et les termes \(\varepsilon\) représentent respectivement la classification optique, le recalage spatial et le support incomplet. La relation géométrique sous-jacente est \(\Delta x_{\mathrm{wl}}\simeq\Delta\eta/\tan\beta\). Ces équations servent ici à organiser les sources possibles du signal : elles n’ont pas été ajustées et aucune de leurs composantes n’est estimée séparément dans cette étude.

### 4.2. La forte association au SSH régional constitue un signal d’alerte pour l’interprétation

Le résultat le plus net est la covariation entre déplacement candidat et variation d’anomalie SSH du produit IBI (Spearman \(\rho=0{,}930\), \(n=33\)). Les dates optiques et les valeurs horaires IBI sont appariées à moins de 30 minutes, mais la maille SSH la plus proche demeure à environ 1,94 km du centre de l’emprise et le produit n’est pas un marégraphe local. La cohérence de cette relation à travers les cellules testées et les seuils de support (\(\rho=0{,}925\) à 250 m; 0,944 à 1 km; 0,933 à 3 km) rend peu plausible qu’elle soit uniquement due à quelques événements à faible support. Elle reste néanmoins une association entre un indicateur optique et un produit régional, et non une correction de niveau d’eau validée.

La littérature montre que l’élévation de la ligne d’eau satellitaire dépend du niveau d’eau et que la correction doit tenir compte de la morphologie de plage; les algorithmes ne se transfèrent pas uniformément entre sites ([Vos et al. (2023)](https://doi.org/10.1038/s43247-023-01001-2); [Konstantinou et al. (2023)](https://doi.org/10.1016/j.margeo.2023.107082)). Dans le cas présent, la pente locale synchronisée avec chaque image, la liaison altimétrique du datum, et les composantes setup/runup ne sont pas disponibles sous une forme qui autorise une inversion fiable de l’équation (1). En conséquence, la corrélation SSH–déplacement indique un risque substantiel de confusion hydrodynamique, mais ne permet ni d’attribuer 93 % du déplacement au niveau d’eau, ni de soustraire une composante déterministe.

La corrélation brute entre déplacement et \(\Delta VHM0\) est, au contraire, quasi nulle (\(\rho=0{,}035\); intervalle bootstrap conditionnel à 95 % : [−0,328; 0,401]). Les corrélations partielles de rang deviennent positives après conditionnement par le SSH et le calendrier d’acquisition (0,479, puis 0,458 après ajout de l’écart à la limite événementielle), mais ces changements ne démontrent pas un effet autonome de la houle. Ils révèlent que la relation dépend de la structure de covariation entre forçage, niveau d’eau et intervalle d’images. Avec 33 événements et des forçages régionaux, ces analyses sont des sensibilités descriptives, non des estimations causales. Le panneau hydrodynamique et la sensibilité partielle doivent donc être lus ensemble.

![Figure 1. Candidate waterline displacement and regional sea-level, wave-height, and acquisition-interval context.](../Hydrodynamic_Context/Figure_multievent_S2_displacement_hydrodynamic_context.png)

*Figure 1. Déplacement des waterlines candidates par événement en fonction (A) de la variation d’anomalie SSH IBI, (B) de la variation de hauteur significative des vagues et (C) de l’intervalle entre images. Les associations sont descriptives; l’IBI fournit un contexte régional et les waterlines ne sont pas validées comme positions morphologiques.*

![Figure 2. Partial-rank sensitivity to sea-level anomaly and acquisition timing.](../Hydrodynamic_Context/Partial_Rank_Sensitivity/Figure_partial_rank_wave_association_sensitivity.png)

*Figure 2. Sensibilité de l’association de rang entre déplacement optique candidat et \(\Delta VHM0\) aux covariables. Les intervalles et plages leave-one-event-out sont conditionnels aux événements retenus; ils ne représentent pas l’incertitude totale du système côtier.*

### 4.3. La robustesse au support spatial ne corrige pas le biais de sélection

L’association déplacement–SSH reste élevée lorsque l’analyse impose un support commun plus long, ce qui réduit la possibilité que le résultat soit porté exclusivement par les segments où les positions pré/post se chevauchent peu. Cette robustesse interne ne résout cependant pas l’attrition en amont : seuls 33 événements sur les 119 de la cohorte catalogue ont fourni des positions communes, soit 27,7 %. Les 86 événements sans mesure exploitable ne doivent pas être interprétés comme des événements sans réponse côtière. La disponibilité des scènes, leur acceptation visuelle et la continuité de la ligne sont des conditions d’observation; elles peuvent sélectionner des situations météorologiques et des états de plage particuliers.

La figure de sensibilité montre que le coefficient SSH demeure stable de 250 à 3 000 m de support commun, tandis que le nombre d’événements diminue de 32 à 27. L’intervalle d’incertitude reste large et conditionnel à l’échantillon; le seuil de support n’est pas une validation indépendante. L’événement E0639 illustre la limite locale : une scène post-événement fortement nuageuse ne laisse que 90 m de support commun. Une seconde inspection des 12 panneaux individuels est consignée dans `Results/QC/MultiEvent_PrePost_Visual_Review/candidate_QA_second_pass_assessment_FR.csv`. La plupart des drapeaux correspondent à des problèmes locaux d’écume, de nuages ou de divergence méthodologique; E0639 se distingue par son support commun limité à 90 m. Cette revue n’a pas modifié les décisions formelles de scènes ni les résultats primaires.

![Figure 3. Association sensitivity to minimum common alongshore support.](../Hydrodynamic_Context/Minimum_Support_Sensitivity/Figure_multievent_minimum_support_sensitivity.png)

*Figure 3. Corrélations de Spearman entre déplacements candidats et variations du SSH IBI ou de \(VHM0\), en fonction du support commun minimal. Les effectifs sont annotés; les bandes représentent l’incertitude bootstrap conditionnelle aux événements conservés.*

### 4.4. Le délai pré/post inclut potentiellement l’impact et une partie de la récupération

Les intervalles entre les images pré- et post-événement s’étendent de 2 à 17 jours, avec une médiane de 5 jours. Le déplacement calculé est donc une différence nette entre deux observations, pas une mesure au pic de la tempête. Il peut réunir la réponse pendant l’événement, les ajustements immédiats après le pic et le début de la récupération. Les suivis instrumentés montrent que les plages peuvent réagir de façon hétérogène le long du rivage, même sous un même forçage, et que la récupération dépend du contexte local et de la saison ([Archetti et al. (2016)](https://doi.org/10.5194/nhess-16-1107-2016); [Biausque et Sénéchal (2018)](https://doi.org/10.5150/revue-paralia.2018.n02)). Des études multi-sites documentent également des trajectoires de récupération très contrastées après des tempêtes énergétiques ([Burvingt et al. (2023)](https://doi.org/10.1016/j.geomorph.2023.108735); [Oliver et al. (2025)](https://doi.org/10.1017/cft.2025.10015)). Ces travaux motivent la prudence temporelle; leurs amplitudes ou durées ne sont pas transférées quantitativement à Anza.

L’absence d’association brute avec \(\Delta VHM0\) ne signifie donc pas que la houle n’a pas d’effet sur la plage. La hauteur significative est un descripteur incomplet de l’énergie incidente et ne capture pas à elle seule la durée, la direction, la période, l’antécédent morphologique ou la récupération entre l’événement et l’image. Les études événementielles qui relient la réponse à l’énergie cumulée utilisent des observations plus rapprochées et des mesures locales du forçage ([Archetti et al. (2016)](https://doi.org/10.5194/nhess-16-1107-2016); [Agulles et al. (2026)](https://doi.org/10.1088/1748-9326/ae9b26)). Les données actuelles permettent un diagnostic d’appariement et de confusion possible, mais pas un bilan d’énergie morphodynamique.

### 4.5. Mise en perspective pour le littoral d’Agadir et contribution de l’étude

À l’échelle locale, une analyse couvrant plusieurs décennies rapporte des évolutions spatiales contrastées de la plage d’Agadir et discute le rôle des aménagements portuaires et côtiers ([Nmiss et al. (2025)](https://doi.org/10.22456/1807-9806.145533)). Cette échelle temporelle et ces indicateurs ne sont pas directement comparables aux différences de waterlines optiques pré/post de quelques jours analysées ici; ils rappellent toutefois qu’une valeur unique de déplacement ne représente pas nécessairement l’ensemble d’un secteur côtier. De même, les réponses observées ailleurs montrent que l’exposition, la géométrie de baie et les caractéristiques de l’état initial peuvent produire une forte variabilité le long du rivage ([Ojeda et al. (2010)](https://doi.org/10.5194/adgeo-26-99-2010); [Oliver et al. (2025)](https://doi.org/10.1017/cft.2025.10015)).

La contribution défendable de cette étude est une procédure de diagnostic événementiel qui rend visibles, dans une même chaîne reproductible, (i) l’attrition entre l’inventaire P95 et les paires mesurables, (ii) la séparation entre lignes candidates et positions morphologiques, (iii) les covariables de niveau marin et de houle, (iv) le support alongshore commun, et (v) la sensibilité aux choix de conditionnement. Le résultat principal n’est pas une nouvelle correction universelle de waterline : c’est la mise en évidence, dans un cas d’étude concret, d’une covariation SSH–waterline suffisamment forte pour interdire l’interprétation directe du déplacement optique comme recul ou accrétion. Cette formulation répond au problème de la faible disponibilité de mesures côtières synchronisées, tout en évitant de présenter un produit régional comme une validation locale.

### 4.6. Conditions nécessaires à une interprétation morphodynamique plus forte

Une prochaine étape devrait associer les images à une mesure locale du niveau d’eau ou à une validation indépendante du modèle régional, à un raccordement altimétrique documenté, à des pentes de plage contemporaines des scènes et à des informations qui bornent le setup/runup. Des images plus rapprochées autour des événements permettraient de séparer davantage l’impact immédiat du début de récupération; des relevés topographiques répétés ou des profils bathymétriques constitueraient la validation morphologique nécessaire. En leur absence, les sorties actuelles doivent rester des déplacements candidats de l’indicateur optique.

Les incertitudes rapportées par bootstrap portent sur la variabilité entre les 33 événements sélectionnés. Elles ne propagent pas les erreurs de classification, de géolocalisation, de pente, de datum, de forçage hydrodynamique, de sélection ni la dépendance spatiale résiduelle. Les 12 scènes signalées ont été contrôlées individuellement et leurs limites sont consignées dans le registre de seconde revue. Si une décision formelle d’acceptation/rejet est ultérieurement modifiée, il faudra réexécuter les analyses qui en dépendent. Aucune conclusion de recul morphologique, d’accrétion, de flux sédimentaire ou d’effet causal de la tempête n’est justifiée par les analyses actuelles.

---

## Notes de révision pour l’auteur — retirer avant soumission

1. La Figure 1 affiche des coefficients arrondis à deux décimales; le texte rapporte les valeurs non arrondies disponibles dans les tableaux (0,930 et 0,035).
2. La Figure 3 et son intervalle bootstrap sont conditionnels aux événements et aux produits disponibles; ne pas les décrire comme une incertitude totale.
3. Les 12 panneaux signalés ont fait l’objet d’une seconde inspection individuelle; le registre `Results/QC/MultiEvent_PrePost_Visual_Review/candidate_QA_second_pass_assessment_FR.csv` consigne les réserves sans modifier les décisions formelles de scènes ni les résultats primaires. E0639 n’offre que 90 m de support commun : conserver sa contribution dans la synthèse descriptive déjà définie, mais s’appuyer sur la sensibilité avec support minimal ≥250 m pour toute affirmation exigeant un support spatial plus robuste.
4. Vérifier les pages exactes des PDF cités et harmoniser les références avec le style du journal choisi. Les DOI sont déjà cliquables dans ce brouillon.
5. Remplacer les numéros provisoires des figures par la numérotation finale de l’article et intégrer le texte au manuscrit complet.
'''

out_path = OUT / "Discussion_draft_FR.md"
out_path.write_text(CONTENT, encoding="utf-8")
print(f"Discussion française créée : {out_path}")
print(f"Figures incorporées : {CONTENT.count('![')}; citations DOI cliquables : {CONTENT.count('https://doi.org/')}")
