# Tableau. Résultats multiévénementiels Sentinel-2 et contrôles de robustesse

| Rubrique | Indicateur | Estimation | Intervalle ou support | n | Note d’interprétation |
|---|---|---:|---|---:|---|
| Échantillon | Événements P95 recensés | 185 | — | — | Inventaire des événements; ce nombre n’est pas le nombre de réponses observées. |
| Échantillon | Cohorte catalogue pré/post | 119 | — | — | Inclut les critères de durée et de disponibilité des scènes pré/post. |
| Échantillon | Paires visuellement retenues | 36 | — | — | Tri optique préliminaire; la revue visuelle doit être confirmée. |
| Échantillon | Paires avec positions candidates communes | 33 | 27,7% de la cohorte catalogue | 33 | Les événements sans positions communes sont non estimables, pas des événements sans impact. |
| Comparaison pré/post | Intervalle d’acquisition pré/post médian | 5,0 jours | 2,0–17,0 jours | 33 paires | Les acquisitions ne sont pas simultanées. |
| Comparaison pré/post | Déplacement candidat médian (médiane des blocs de 250 m) | 10,0 m | -57,5 à 105,0 m | 33 événements | Déplacement de ligne d’eau candidate; positif vers l’est/terre selon l’orientation locale, non une mesure validée de recul/accrétion. |
| Contexte hydrodynamique | Déplacement candidat vs anomalie SSH IBI | ρ = 0,930 | [0,820 ; 0,971] | 33 | Association descriptive conditionnelle au produit IBI et aux 33 paires retenues. |
| Robustesse au support | Déplacement vs SSH; support commun ≥ 1 km | ρ = 0,944 | [0,855 ; 0,976] | 30 | Seuil de robustesse post hoc; ne remplace pas l’échantillon primaire. |
| Robustesse au support | Déplacement vs SSH; support commun ≥ 3 km | ρ = 0,933 | [0,822 ; 0,973] | 27 | Seuil de robustesse post hoc; ne remplace pas l’échantillon primaire. |
| Contexte hydrodynamique | Déplacement candidat vs ΔVHM0, association brute | ρ = 0,035 | [-0,327 ; 0,391] | 33 | Association faible; ne permet pas d’exclure une relation conditionnelle ou non linéaire. |
| Sensibilité de rang partielle | Ajusté sur l’anomalie SSH | ρ partiel = 0,427 | [-0,004 ; 0,673] | 33 | Résidualisation des rangs; résultat exploratoire et sensible au jeu de covariables. |
| Sensibilité de rang partielle | Ajusté sur l’anomalie SSH et l’intervalle des images | ρ partiel = 0,479 | [0,067 ; 0,725] | 33 | Résidualisation des rangs; résultat exploratoire et sensible au jeu de covariables. |
| Sensibilité de rang partielle | Ajout de l’écart temporel à la limite de l’événement | ρ partiel = 0,458 | [0,034 ; 0,718] | 33 | Résidualisation des rangs; résultat exploratoire et sensible au jeu de covariables. |
| Contrôle visuel | Panneaux signalés pour examen rapproché | 12 / 66 | 12 événements | — | Pré-tri à l’échelle de planches; les sélections principales n’ont pas été modifiées. |
| Contrôle visuel | Cas prioritaire E0639 | 90 m communs; 10 rangées | scène post-événement nuageuse | 1 événement | Support insuffisant pour interpréter comme déplacement côtier représentatif. |
| Support spatial | Paires avec moins de 1 km de positions communes | 3 | sur 33 paires | 3 événements | Ces paires sont écartées uniquement dans le diagnostic de seuil; elles restent dans l’échantillon primaire. |

Note : ρ désigne le coefficient de Spearman. Les intervalles bootstrap sont conditionnels aux événements et aux produits retenus; ils ne propagent pas les incertitudes de classification, géolocalisation, datum, marée locale, setup/runup ou sélection. Les sensibilités par seuil spatial sont des diagnostics post hoc et les lignes d’eau restent des candidates optiques.
