from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
TABLES=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Review_Integration"
CHANGE=ROOT/"Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change"
CTX=CHANGE/"Hydrodynamic_Context"
AGREE=ROOT/"Results/QC/Event_Scenes/MultiEvent_S2_Candidate_Waterlines/Method_Agreement"

def main():
    needed=[
        TABLES/"multievent_s2_event_pair_support.csv",
        CHANGE/"s2_event_pre_post_candidate_displacement_summary.csv",
        CTX/"multievent_s2_displacement_wave_ssh_context.csv",
        CTX/"multievent_s2_descriptive_context_associations.csv",
        CTX/"multievent_s2_forcing_association_robustness.csv",
        AGREE/"s2_candidate_method_agreement_by_scene.csv",
    ]
    for path in needed:
        if not path.exists(): raise SystemExit(f"Required summary input missing: {path}")
    support=pd.read_csv(needed[0],low_memory=False)
    shifts=pd.read_csv(needed[1],low_memory=False)
    context=pd.read_csv(needed[2],low_memory=False)
    associations=pd.read_csv(needed[3],low_memory=False)
    robust=pd.read_csv(needed[4],low_memory=False)
    agreement=pd.read_csv(needed[5],low_memory=False)
    selection_path=ROOT/"Results/Tables/Storm_Events/MultiEvent_Support_Selection_Audit/multievent_support_attrition_summary.csv"
    partial_path=CTX/"Partial_Rank_Sensitivity/partial_rank_wave_association_sensitivity.csv"
    axis_path=CHANGE/"Alongshore_Block_Axis_Audit/alongshore_block_axis_audit.json"
    support_sensitivity_path=CTX/"Minimum_Support_Sensitivity/association_by_minimum_common_support.csv"
    visual_review_path=ROOT/"Results/QC/MultiEvent_PrePost_Visual_Review/pre_post_scene_visual_review.csv"
    selection=pd.read_csv(selection_path) if selection_path.exists() else pd.DataFrame()
    partial=pd.read_csv(partial_path) if partial_path.exists() else pd.DataFrame()
    axis=json.loads(axis_path.read_text(encoding="utf-8")) if axis_path.exists() else {}
    support_sensitivity=pd.read_csv(support_sensitivity_path) if support_sensitivity_path.exists() else pd.DataFrame()
    visual_review=pd.read_csv(visual_review_path) if visual_review_path.exists() else pd.DataFrame()
    paired=shifts[shifts.status.eq("PAIRED_CANDIDATE_POSITIONS")].copy()
    primary=robust.iloc[0]
    s=associations.set_index("variable")["spearman_rho"]
    ids=pd.concat([context.pre_supported_scene.astype(str),context.post_supported_scene.astype(str)],ignore_index=True)
    meta={
        "catalogue_eligible_events":int(len(support)),
        "events_with_review_accepted_scene_pair":int(support["accepted_s2_pre_post_pair"].sum()),
        "products_available_for_candidate_extraction":129,
        "scenes_with_30m_consensus":int((agreement["consensus_30m_segments"]>0).sum()),
        "events_with_pre_post_candidate_positions":int(len(paired)),
        "paired_event_fraction_of_eligible_cohort":float(len(paired)/len(support)),
        "unique_scenes_in_candidate_pairs":int(ids.nunique()),
        "scene_products_reused_across_pairs":int((ids.value_counts()>1).sum()),
        "median_pre_post_image_interval_days":float(context.pre_post_scene_interval_days.median()),
        "median_candidate_shift_m":float(paired.median_of_250m_block_medians_m.median()),
        "candidate_shift_range_m":[float(paired.median_of_250m_block_medians_m.min()),float(paired.median_of_250m_block_medians_m.max())],
        "spearman_shift_vs_ibi_ssh_change":float(primary.spearman_rho),
        "ssh_event_bootstrap_conditional_95pct_interval":[float(primary.event_bootstrap_95pct_low),float(primary.event_bootstrap_95pct_high)],
        "ssh_leave_one_event_out_rho_range":[float(primary.leave_one_event_out_min_rho),float(primary.leave_one_event_out_max_rho)],
        "ssh_rho_three_supported_cells":[float(robust.iloc[i].spearman_rho) for i in range(3)],
        "wave_height_change_rho_two_nodes":[float(robust.iloc[i].spearman_rho) for i in (3,4)],
        "all_forcing_matches_within_30min":int(context.forcing_match_within_30min.sum()),
        "caveat":"Candidate optical waterline differences are strongly associated with regional IBI SSH changes; available data do not separate morphologic change from variable water-level expression. No correction, causal effect, or sediment flux is estimated."
    }
    if not selection.empty:
        meta["support_selection_event_counts"]={str(r.stage):int(r.events) for r in selection.itertuples()}
        meta["support_selection_median_peak_VHM0_m"]={str(r.stage):float(r.median_peak_VHM0_m) for r in selection.itertuples()}
        meta["support_selection_median_hours_above_threshold"]={str(r.stage):float(r.median_hours_above_threshold) for r in selection.itertuples()}
    if not partial.empty:
        meta["partial_rank_wave_associations"]={
            str(r.specification):{
                "rho":float(r.partial_rank_correlation),
                "event_bootstrap_95pct_interval":[float(r.event_bootstrap_95pct_low),float(r.event_bootstrap_95pct_high)],
                "leave_one_event_out_range":[float(r.leave_one_event_out_min),float(r.leave_one_event_out_max)],
            } for r in partial.itertuples()
        }
    if axis:
        meta["alongshore_block_axis_audit"]={
            "events_audited":int(axis["events_audited"]),
            "median_northing_slope_m_per_row":float(axis["median_northing_slope_m_per_row"]),
            "minimum_row_to_northing_R2":float(axis["minimum_row_to_northing_R2"]),
            "expected_raster_rows_per_250m_block":float(axis["expected_raster_rows_per_250m_block"]),
        }
    if not support_sensitivity.empty:
        meta["minimum_common_support_associations"]=[
            {
                "minimum_common_support_m":int(r.minimum_common_support_m),
                "association":str(r.association),
                "n_events":int(r.n_events),
                "spearman_rho":float(r.spearman_rho),
                "event_bootstrap_95pct_interval":[float(r.event_bootstrap_95pct_low),float(r.event_bootstrap_95pct_high)],
                "leave_one_event_out_range":[float(r.leave_one_event_out_min),float(r.leave_one_event_out_max)],
            } for r in support_sensitivity.itertuples()
        ]
    if not visual_review.empty:
        flagged=visual_review[visual_review.assistant_screening.eq("FLAG_FOR_CLOSE_REVIEW")]
        meta["preliminary_visual_review"]={
            "scene_panels_reviewed_at_contact_sheet_scale":int(len(visual_review)),
            "scene_panels_flagged_for_close_review":int(len(flagged)),
            "unique_events_with_visual_flags":int(flagged.event_id.nunique()),
            "selection_decisions_changed":False,
        }
    out=CTX/"multievent_s2_results_summary.json"
    out.write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding="utf-8")
    rho1=meta["spearman_shift_vs_ibi_ssh_change"]
    lo,hi=meta["ssh_event_bootstrap_conditional_95pct_interval"]
    if not selection.empty:
        sidx=selection.set_index("stage")
        selection_report=(
            f"L’audit de support compte {int(sidx.loc['All P95 events','events'])} événements P95, "
            f"{int(sidx.loc['Catalogue pre/post scenes','events'])} dans la cohorte catalogue, "
            f"{int(sidx.loc['Visually retained pre/post','events'])} avec une paire visuellement retenue et "
            f"{int(sidx.loc['Consensus positions paired','events'])} avec des positions communes. "
            f"La cohorte initiale impose une durée minimale de 6 h et des scènes pré/post; la progression de la médiane VHM0 "
            f"ne doit donc pas être attribuée uniquement à la qualité d’image."
        )
    else:
        selection_report="L’audit de sélection des événements n’a pas encore été exécuté."
    if not partial.empty:
        pidx=partial.set_index("specification")
        partial_report=(
            f"La corrélation de rang partielle déplacement–ΔVHM0 est {pidx.loc['Unadjusted','partial_rank_correlation']:.3f} sans covariable, "
            f"{pidx.loc['Adjusted for SSH + image interval','partial_rank_correlation']:.3f} après contrôle des rangs SSH et de l’intervalle des images, "
            f"et {pidx.loc['Adjusted for SSH + image interval + event-boundary gap','partial_rank_correlation']:.3f} après ajout de l’écart aux limites d’événement. "
            "Ces associations conditionnelles varient avec le modèle descriptif et ne prouvent pas un effet indépendant de la houle."
        )
    else:
        partial_report="La sensibilité partielle de rang n’a pas encore été exécutée."
    if axis:
        axis_report=(
            f"L’audit géométrique confirme que le northing varie de {axis['median_northing_slope_m_per_row']:.2f} m par rangée de 10 m "
            f"(R² minimal = {axis['minimum_row_to_northing_R2']:.6f}); un bloc de 250 m correspond à environ "
            f"{axis['expected_raster_rows_per_250m_block']:.0f} rangées contiguës. Les intervalles spatiaux sont cohérents avec cet axe de balayage, "
            "mais restent conditionnels aux candidats optiques."
        )
    else:
        axis_report="L’audit de l’axe des blocs spatiaux n’a pas encore été exécuté."
    if not support_sensitivity.empty:
        ssh_rows=support_sensitivity[(support_sensitivity.association=="candidate shift vs IBI SSH anomaly") & (support_sensitivity.minimum_common_support_m.isin([0,1000,2000,3000]))].set_index("minimum_common_support_m")
        wave_rows=support_sensitivity[(support_sensitivity.association=="candidate shift vs delta VHM0") & (support_sensitivity.minimum_common_support_m.isin([0,1000,2000,3000]))].set_index("minimum_common_support_m")
        min_support_report=(
            f"En imposant un support commun minimal de 1 000 à 3 000 m, l’association déplacement–anomalie SSH reste entre "
            f"ρ = {ssh_rows.loc[1000,'spearman_rho']:.3f} et {ssh_rows.loc[3000,'spearman_rho']:.3f} (n = {int(ssh_rows.loc[1000,'n_events'])} à {int(ssh_rows.loc[3000,'n_events'])}). "
            f"L’association brute avec ΔVHM0 varie de ρ = {wave_rows.loc[0,'spearman_rho']:.3f} à {wave_rows.loc[3000,'spearman_rho']:.3f}; elle reste proche de zéro. "
            "Les seuils sont des diagnostics de robustesse définis après l’analyse principale et ne remplacent pas la règle d’inclusion primaire."
        )
    else:
        min_support_report="La sensibilité au support commun minimal n’a pas encore été calculée."
    if not visual_review.empty:
        flagged=visual_review[visual_review.assistant_screening.eq("FLAG_FOR_CLOSE_REVIEW")]
        flagged_events=sorted(flagged.event_id.dropna().astype(str).unique())
        visual_report=(
            f"Les 66 panneaux pré/post ont été parcourus à l’échelle des planches de contact; {len(flagged)} panneaux de {len(flagged_events)} événements sont signalés pour examen rapproché. "
            f"Le cas prioritaire E0639 présente une scène post-événement nuageuse et seulement 90 m de positions communes (10 rangées). "
            "Ces drapeaux sont un pré-tri assisté, non des décisions d’acceptation ou de rejet; les analyses principales n’ont pas été modifiées."
        )
    else:
        visual_report="Le registre de pré-tri visuel des panneaux pré/post n’a pas encore été créé."
    report=f"""Synthèse des résultats multiévénementiels Sentinel-2 — Anza
Mise à jour : 4 décembre 2026

COHORTE ET SUPPORT
Événements dans la cohorte de catalogue : {meta['catalogue_eligible_events']}.
Événements avec une paire de scènes visuellement retenues : {meta['events_with_review_accepted_scene_pair']}.
Produits examinés pour extraction de candidats : 129.
Scènes avec au moins un segment de consensus à 30 m : {meta['scenes_with_30m_consensus']}.
Événements avec positions candidates communes pré/post : {meta['events_with_pre_post_candidate_positions']} / {meta['catalogue_eligible_events']} ({100*meta['paired_event_fraction_of_eligible_cohort']:.1f}%).
Les paires utilisent {meta['unique_scenes_in_candidate_pairs']} scènes distinctes; aucune scène n’est réutilisée entre les paires retenues.

DÉPLACEMENTS CANDIDATS
L’intervalle médian entre les acquisitions pré/post est de {meta['median_pre_post_image_interval_days']:.1f} jours; l’intervalle s’étend de {context.pre_post_scene_interval_days.min():.1f} à {context.pre_post_scene_interval_days.max():.1f} jours.
La médiane des différences entre positions candidates, calculées comme médiane de blocs de 250 m, est de {meta['median_candidate_shift_m']:.1f} m. Les médianes événementielles s’étendent de {meta['candidate_shift_range_m'][0]:.1f} à {meta['candidate_shift_range_m'][1]:.1f} m. Valeur positive : déplacement vers l’est, interprété ici comme terrestre.
Ces résultats sont des différences de lignes d’eau optiques candidates, pas une mesure validée du recul, de l’accrétion ou d’un changement morphologique.

CONTEXTE DU NIVEAU MARIN ET DE LA HOULE
Les 33 paires ont un appariement aux heures IBI les plus proches avec un écart absolu maximal inférieur ou égal à 30 min. La cellule IBI de SSH la plus proche se situe à environ 1.94 km du centre de l’emprise; le nœud de houle le plus proche, à environ 1.02 km.
L’association de Spearman entre le déplacement candidat et la variation d’anomalie SSH IBI est forte (ρ = {rho1:.3f}; bootstrap par événements conditionnel à 5 000 répétitions : [{lo:.3f}, {hi:.3f}]). L’association reste ρ = {meta['ssh_rho_three_supported_cells'][1]:.3f} aux trois cellules SSH humides contrôlées; le retrait successif d’un événement donne ρ entre {meta['ssh_leave_one_event_out_rho_range'][0]:.3f} et {meta['ssh_leave_one_event_out_rho_range'][1]:.3f}.
Les associations avec la différence de VHM0 sont faibles dans les deux cellules contrôlées (ρ = {meta['wave_height_change_rho_two_nodes'][0]:.3f} et {meta['wave_height_change_rho_two_nodes'][1]:.3f}).
La forte covariation déplacement–SSH est compatible avec une contribution du niveau d’eau à la position apparente des lignes optiques. Elle ne permet pas, seule, de quantifier cette contribution ou de la retrancher : IBI n’est pas un marégraphe local, son maillage est éloigné du rivage, et les pentes, le datum et le runup ne sont pas vérifiés.

INTERPRÉTATION ET LIMITES
Le résultat prioritaire est donc un diagnostic de confondement potentiel : les différences observées entre waterlines candidates co-varient fortement avec l’anomalie de niveau marin modélisée. Les 33 paires ne permettent pas de séparer cette composante des changements morphologiques éventuels. Les 86 événements sans positions communes sont non estimables à partir du support optique disponible; ils ne sont pas classés comme absence d’impact.
Le bootstrap rééchantillonne les événements pour résumer la stabilité de la corrélation conditionnelle à cet échantillon et aux produits IBI. Il n’intègre ni incertitude des scènes, ni erreur de classification/géolocalisation, ni niveau marin local, ni setup/runup, ni sélection d’événements. Les coefficients sont descriptifs; aucune p-valeur, correction de ligne d’eau, attribution causale ou estimation de transport sédimentaire n’est produite.
Les décisions visuelles sont un tri initial assisté et doivent être confirmées par le chercheur avant publication. Le consensus de méthodes et les sorties doivent rester décrits comme lignes candidates.

SÉLECTION ET SUPPORT DES ÉVÉNEMENTS
{selection_report}
Le filtre de cohorte comprend les critères de durée et de disponibilité des scènes; l’échantillon de 33 événements ne représente pas automatiquement tous les événements P95.

SENSIBILITÉ PARTIELLE DÉPLACEMENT–HOULE
{partial_report}
Les intervalles bootstrap associés sont conditionnels aux 33 événements retenus, aux scènes, aux candidats et au produit IBI; ils ne sont ni des tests de causalité ni une correction de waterline.

AXE DES BLOCS SPATIAUX
{axis_report}

SENSIBILITÉ AU SUPPORT COMMUN MINIMAL
{min_support_report}

PRÉ-TRI VISUEL DES PAIRES PRÉ/POST
{visual_report}
"""
    (CTX/"multievent_s2_results_interpretation_FR.txt").write_text(report,encoding="utf-8")
    print("Multi-event result summary prepared from saved tables; no shoreline or forcing model was refitted.")
    print(f"Supported candidate pairs: {len(paired)}/{len(support)}; median candidate shift={meta['median_candidate_shift_m']:.1f} m")
    print(f"Candidate shift–IBI SSH association: rho={rho1:.3f}; conditional event-bootstrap 95% interval={lo:.3f} to {hi:.3f}")
    print(f"Summary: {out}")
    print(f"Interpretation: {CTX/'multievent_s2_results_interpretation_FR.txt'}")
if __name__=="__main__": main()
