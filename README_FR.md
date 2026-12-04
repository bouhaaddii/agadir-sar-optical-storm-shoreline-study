# Présentation française

Le fichier [`README.md`](README.md) donne le résumé du projet, son état d’analyse, les sources de données, les limites d’interprétation et les instructions de clonage avec Git LFS. Le détail des commandes PowerShell, dans l’ordre, se trouve dans [`PIPELINE_POWERSHELL_FR.md`](PIPELINE_POWERSHELL_FR.md).

## Auteurs

Amine Bouhadi¹*, Lamiae Khali Issa¹, Ahmed Raissouni¹ et Abdelkrim El Arrim¹  
¹ Marine Environment and Natural Hazards Research Team, Faculty of Sciences and Techniques of Tangier, Abdelmalek Essaadi University, Morocco  
Auteur correspondant : [amine.bouhadi@etu.uae.ac.ma](mailto:amine.bouhadi@etu.uae.ac.ma) · [ORCID 0009-0001-1446-1575](https://orcid.org/0009-0001-1446-1575)

## Résumé de l’analyse actuelle

L’analyse multiévénementielle porte sur les waterlines candidates Sentinel-2 d’Anza, confrontées au contexte régional de houle et de niveau marin IBI. Sur 185 événements candidats, 119 satisfaisaient la règle de cohorte fondée sur le catalogue, 36 paires ont été retenues après examen visuel et 33 présentaient des positions candidates communes. Le déplacement candidat médian est de 10 m; les médianes événementielles vont de −57,5 à 105 m. L’écart médian entre acquisitions est de cinq jours.

L’association de rang entre le déplacement candidat et la variation de l’anomalie SSH IBI est forte (ρ de Spearman = 0,930; intervalle bootstrap événementiel conditionnel à 95 % : 0,820–0,971). L’association brute avec la variation de VHM0 est faible (ρ = 0,035). Ces diagnostics observationnels ne valident pas un recul ou une accrétion, n’établissent pas un effet causal des tempêtes et ne fournissent pas de flux sédimentaire. Les lignes radar expérimentales sont conservées séparément des résultats optiques.

Le dépôt comprend les scripts, les données d’entrée et les résultats. Les PDF de références, les documents de soumission, les caches QA locaux et les fichiers temporaires en sont exclus. Les données binaires sont gérées avec Git LFS; lancer `git lfs pull` après le clonage pour les récupérer.
