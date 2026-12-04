from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change/Manuscript_Ready_FR/Conclusion_draft_FR.md"
TEXT = """# Conclusion — brouillon français

Cette étude a évalué dans quelle mesure des images optiques Sentinel-2 permettent de comparer des lignes d’eau candidates avant et après des événements de forte houle à Anza, en tenant compte de la disponibilité des images, du support alongshore commun et du contexte régional de niveau marin. Sur les 119 événements satisfaisant les critères initiaux de cohorte, 33 seulement ont fourni des positions communes pré/post; la médiane des déplacements événementiels est de 10 m, avec des valeurs allant de −57,5 à 105 m. La distribution ne soutient pas une réponse uniforme du rivage et les déplacements restent des différences d’indicateurs optiques, non des mesures validées d’érosion ou d’accrétion.

Le résultat le plus robuste est la forte association entre déplacement candidat et variation d’anomalie SSH IBI (Spearman \\(\\rho=0{,}930\\); intervalle bootstrap événementiel conditionnel à 95 % : [0,820; 0,971]). Elle persiste dans les analyses de support commun, avec \\(\\rho\\) de 0,925 à 0,944 lorsque le minimum imposé augmente de 250 à 3 000 m. À l’inverse, l’association brute au changement de hauteur significative des vagues est proche de zéro (\\(\\rho=0{,}035\\); intervalle conditionnel : [−0,328; 0,401]); les coefficients partiels changent lorsque le SSH et le calendrier d’acquisition sont pris en compte. Ces résultats caractérisent une sensibilité hydrodynamique et statistique du signal observé. Ils ne quantifient pas la part du déplacement causée par le niveau d’eau et ne démontrent pas l’absence d’une réponse morphologique à la houle.

La contribution principale est donc un cadre d’observabilité événementielle qui rapporte conjointement l’attrition de l’échantillon, les positions optiques candidates, le support spatial disponible et les associations avec les forçages régionaux. Il aide à éviter qu’une variation de waterline soit automatiquement interprétée comme un déplacement du trait de côte. Son domaine d’application demeure celui des événements et des acquisitions observés à un seul secteur d’Anza; les événements sans paire exploitable ne peuvent être classés comme sans réponse.

Une attribution morphodynamique plus forte nécessitera des mesures locales synchronisées du niveau d’eau, un datum documenté, des pentes de plage contemporaines des images et des contraintes indépendantes sur le setup et le runup. Des acquisitions plus rapprochées et des relevés topographiques répétés permettront ensuite de distinguer l’impact de la tempête du début de la récupération. Jusqu’à l’obtention de ces observations, les résultats doivent être rapportés comme un diagnostic reproductible de lignes d’eau candidates et de leurs limites, et non comme une estimation de recul, d’accrétion ou de transport sédimentaire.
"""
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(TEXT, encoding="utf-8")
print(f"Conclusion française créée : {OUT}")
