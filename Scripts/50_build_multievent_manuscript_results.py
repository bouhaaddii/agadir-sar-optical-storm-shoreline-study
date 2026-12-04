"""Build a manuscript-ready French results table and paragraph from saved outputs."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
CHANGE = ROOT / "Results/Tables/Storm_Events/MultiEvent_S2_Optical_PrePost_Change"
CTX = CHANGE / "Hydrodynamic_Context"
OUT = CHANGE / "Manuscript_Ready_FR"


def fnum(x, digits=3):
    return f"{float(x):.{digits}f}"


def interval(a, b, digits=3):
    return f"[{float(a):.{digits}f} ; {float(b):.{digits}f}]"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    meta = json.loads((CTX / "multievent_s2_results_summary.json").read_text(encoding="utf-8"))
    support = pd.read_csv(CTX / "Minimum_Support_Sensitivity/association_by_minimum_common_support.csv")
    partial = pd.read_csv(CTX / "Partial_Rank_Sensitivity/partial_rank_wave_association_sensitivity.csv")
    selection = pd.read_csv(ROOT / "Results/Tables/Storm_Events/MultiEvent_Support_Selection_Audit/multievent_support_attrition_summary.csv")
    visual = pd.read_csv(ROOT / "Results/QC/MultiEvent_PrePost_Visual_Review/pre_post_scene_visual_review.csv")
    support_flags = pd.read_csv(CTX / "Minimum_Support_Sensitivity/multievent_support_and_visual_flags.csv")

    rows = []
    def add(group, metric, estimate, uncertainty, n, note):
        rows.append({"Rubrique": group, "Indicateur": metric, "Estimation": estimate,
                     "Intervalle_ou_plage": uncertainty, "n": n, "Note_d_interpretation": note})

    stages = selection.set_index("stage")["events"].astype(int)
    add("Échantillon", "Événements P95 recensés", str(stages.loc["All P95 events"]), "—", "—",
        "Inventaire des événements; ce nombre n’est pas le nombre de réponses observées.")
    add("Échantillon", "Cohorte catalogue pré/post", str(stages.loc["Catalogue pre/post scenes"]), "—", "—",
        "Inclut les critères de durée et de disponibilité des scènes pré/post.")
    add("Échantillon", "Paires visuellement retenues", str(stages.loc["Visually retained pre/post"]), "—", "—",
        "Tri optique préliminaire; la revue visuelle doit être confirmée.")
    add("Échantillon", "Paires avec positions candidates communes", str(stages.loc["Consensus positions paired"]),
        f"{100*meta['paired_event_fraction_of_eligible_cohort']:.1f}% de la cohorte catalogue", str(meta["events_with_pre_post_candidate_positions"]),
        "Les événements sans positions communes sont non estimables, pas des événements sans impact.")
    add("Comparaison pré/post", "Intervalle d’acquisition pré/post médian", f"{meta['median_pre_post_image_interval_days']:.1f} jours",
        f"{float(pd.read_csv(CTX / 'multievent_s2_displacement_wave_ssh_context.csv').pre_post_scene_interval_days.min()):.1f}–{float(pd.read_csv(CTX / 'multievent_s2_displacement_wave_ssh_context.csv').pre_post_scene_interval_days.max()):.1f} jours",
        "33 paires", "Les acquisitions ne sont pas simultanées.")
    add("Comparaison pré/post", "Déplacement candidat médian (médiane des blocs de 250 m)",
        f"{meta['median_candidate_shift_m']:.1f} m", f"{meta['candidate_shift_range_m'][0]:.1f} à {meta['candidate_shift_range_m'][1]:.1f} m",
        "33 événements", "Déplacement de ligne d’eau candidate; positif vers l’est/terre selon l’orientation locale, non une mesure validée de recul/accrétion.")

    primary = meta["minimum_common_support_associations"]
    primary_ssh = next(r for r in primary if r["association"] == "candidate shift vs IBI SSH anomaly" and r["minimum_common_support_m"] == 0)
    add("Contexte hydrodynamique", "Déplacement candidat vs anomalie SSH IBI",
        f"ρ = {fnum(primary_ssh['spearman_rho'])}", interval(*primary_ssh["event_bootstrap_95pct_interval"]),
        str(primary_ssh["n_events"]), "Association descriptive conditionnelle au produit IBI et aux 33 paires retenues.")
    for threshold in (1000, 3000):
        rec = next(r for r in primary if r["association"] == "candidate shift vs IBI SSH anomaly" and r["minimum_common_support_m"] == threshold)
        add("Robustesse au support", f"Déplacement vs SSH; support commun ≥ {threshold/1000:g} km",
            f"ρ = {fnum(rec['spearman_rho'])}", interval(*rec["event_bootstrap_95pct_interval"]), str(rec["n_events"]),
            "Seuil de robustesse post hoc; ne remplace pas l’échantillon primaire.")
    raw_wave = next(r for r in primary if r["association"] == "candidate shift vs delta VHM0" and r["minimum_common_support_m"] == 0)
    partial_by_name = partial.set_index("specification")
    raw_wave_ci = partial_by_name.loc["Unadjusted"]
    add("Contexte hydrodynamique", "Déplacement candidat vs ΔVHM0, association brute",
        f"ρ = {fnum(raw_wave['spearman_rho'])}", interval(raw_wave_ci.event_bootstrap_95pct_low, raw_wave_ci.event_bootstrap_95pct_high), str(raw_wave["n_events"]),
        "Association faible; ne permet pas d’exclure une relation conditionnelle ou non linéaire.")
    for rec in partial.itertuples():
        if rec.specification == "Unadjusted":
            continue
        specification_fr = {
            "Adjusted for SSH anomaly": "Ajusté sur l’anomalie SSH",
            "Adjusted for SSH + image interval": "Ajusté sur l’anomalie SSH et l’intervalle des images",
            "Adjusted for SSH + image interval + event-boundary gap": "Ajout de l’écart temporel à la limite de l’événement",
        }.get(rec.specification, str(rec.specification))
        add("Sensibilité de rang partielle", specification_fr, f"ρ partiel = {fnum(rec.partial_rank_correlation)}",
            interval(rec.event_bootstrap_95pct_low, rec.event_bootstrap_95pct_high), str(int(rec.n_events)),
            "Résidualisation des rangs; résultat exploratoire et sensible au jeu de covariables.")

    qa = meta.get("preliminary_visual_review", {})
    add("Contrôle visuel", "Panneaux signalés pour examen rapproché",
        f"{qa.get('scene_panels_flagged_for_close_review', 'n.d.')} / {qa.get('scene_panels_reviewed_at_contact_sheet_scale', 'n.d.')}",
        f"{qa.get('unique_events_with_visual_flags', 'n.d.')} événements", "—",
        "Pré-tri à l’échelle de planches; les sélections principales n’ont pas été modifiées.")
    add("Contrôle visuel", "Cas prioritaire E0639", "90 m communs; 10 rangées",
        "scène post-événement nuageuse", "1 événement", "Support insuffisant pour interpréter comme déplacement côtier représentatif.")
    add("Support spatial", "Paires avec moins de 1 km de positions communes",
        str(int((support_flags["paired_alongshore_length_m"] < 1000).sum())), "sur 33 paires", "3 événements",
        "Ces paires sont écartées uniquement dans le diagnostic de seuil; elles restent dans l’échantillon primaire.")

    table = pd.DataFrame(rows)
    table_path = OUT / "Table_multievent_results_FR.md"
    lines = ["# Tableau. Résultats multiévénementiels Sentinel-2 et contrôles de robustesse", "",
             "| Rubrique | Indicateur | Estimation | Intervalle ou support | n | Note d’interprétation |",
             "|---|---|---:|---|---:|---|"]
    for r in rows:
        values = [str(r[k]).replace("|", "\\|").replace("\n", " ") for k in ("Rubrique", "Indicateur", "Estimation", "Intervalle_ou_plage", "n", "Note_d_interpretation")]
        lines.append("| " + " | ".join(values) + " |")
    lines += ["", "Note : ρ désigne le coefficient de Spearman. Les intervalles bootstrap sont conditionnels aux événements et aux produits retenus; ils ne propagent pas les incertitudes de classification, géolocalisation, datum, marée locale, setup/runup ou sélection. Les sensibilités par seuil spatial sont des diagnostics post hoc et les lignes d’eau restent des candidates optiques."]
    table_text = re.sub(r"(?<=\d)\.(?=\d)", ",", "\n".join(lines) + "\n")
    table_path.write_text(table_text, encoding="utf-8")

    support_1000 = next(r for r in primary if r["association"] == "candidate shift vs IBI SSH anomaly" and r["minimum_common_support_m"] == 1000)
    support_3000 = next(r for r in primary if r["association"] == "candidate shift vs IBI SSH anomaly" and r["minimum_common_support_m"] == 3000)
    text = (
        f"Sur les {stages.loc['All P95 events']} événements P95 recensés, {stages.loc['Catalogue pre/post scenes']} satisfaisaient les critères de cohorte catalogue; "
        f"{stages.loc['Visually retained pre/post']} disposaient d’une paire pré/post visuellement retenue et {stages.loc['Consensus positions paired']} avaient des positions candidates communes. "
        f"La comparaison repose donc sur {100*meta['paired_event_fraction_of_eligible_cohort']:.1f}% de la cohorte catalogue. L’intervalle médian entre acquisitions était de {meta['median_pre_post_image_interval_days']:.1f} jours. "
        f"La médiane des déplacements événementiels, construits à partir des médianes de blocs de 250 m, était de {meta['median_candidate_shift_m']:.1f} m (étendue des médianes : {meta['candidate_shift_range_m'][0]:.1f} à {meta['candidate_shift_range_m'][1]:.1f} m). "
        f"Le déplacement candidat était fortement associé à la variation d’anomalie SSH IBI (Spearman ρ = {primary_ssh['spearman_rho']:.3f}; IC bootstrap événementiel conditionnel à 95 % : {interval(*primary_ssh['event_bootstrap_95pct_interval'])}). "
        f"Cette association persistait en imposant un support commun minimal de 1 km (n = {support_1000['n_events']}; ρ = {support_1000['spearman_rho']:.3f}) ou de 3 km (n = {support_3000['n_events']}; ρ = {support_3000['spearman_rho']:.3f}). "
        f"L’association brute avec ΔVHM0 était faible (ρ = {raw_wave['spearman_rho']:.3f}; IC conditionnel à 95 % : {interval(*raw_wave['event_bootstrap_95pct_interval'])}). "
        f"Après contrôle des rangs SSH et de l’intervalle entre images, la corrélation partielle déplacement–ΔVHM0 atteignait {partial_by_name.loc['Adjusted for SSH + image interval','partial_rank_correlation']:.3f}; elle était de {partial_by_name.loc['Adjusted for SSH + image interval + event-boundary gap','partial_rank_correlation']:.3f} après ajout de l’écart aux limites d’événement. "
        f"Ces résultats décrivent des associations sensibles au conditionnement et au support optique. Ils ne séparent pas la variation du niveau d’eau, la réponse morphologique, l’écume, la géolocalisation et les erreurs de classification; aucune correction de ligne d’eau ni attribution causale n’est estimée."
    )
    paragraph_path = OUT / "Results_paragraph_FR.txt"
    paragraph_path.write_text(re.sub(r"(?<=\d)\.(?=\d)", ",", text) + "\n", encoding="utf-8")
    (OUT / "table_caption_FR.txt").write_text(
        "Tableau. Déplacements de lignes d’eau candidates Sentinel-2, contexte hydrodynamique et diagnostics de robustesse multiévénementiels. Les déplacements sont les médianes événementielles des médianes de blocs de 250 m. Les coefficients de Spearman et les intervalles bootstrap par événement sont conditionnels aux paires de scènes retenues et aux produits IBI régionaux. Les seuils de support sont des contrôles de sensibilité post hoc; aucun ne constitue une validation indépendante du rivage ou une estimation causale. Les drapeaux visuels indiquent les scènes à examiner de plus près et ne modifient pas l’échantillon primaire.\n",
        encoding="utf-8",
    )
    (OUT / "table_caption_EN.txt").write_text(
        "Table. Multi-event Sentinel-2 candidate-waterline displacement, hydrodynamic context, and robustness diagnostics. Displacements are event-level medians of 250 m alongshore-block medians. Spearman coefficients and event-bootstrap intervals are conditional on the selected scene pairs and regional IBI products. Minimum-support thresholds are post hoc sensitivity checks; none constitutes an independent shoreline validation or causal effect estimate. Visual flags identify panels requiring closer inspection and do not alter the primary sample.\n",
        encoding="utf-8",
    )
    print(f"Manuscript-ready French results table: {table_path}")
    print(f"Manuscript-ready French results paragraph: {paragraph_path}")
    print(f"English table caption: {OUT / 'table_caption_EN.txt'}")


if __name__ == "__main__":
    main()
