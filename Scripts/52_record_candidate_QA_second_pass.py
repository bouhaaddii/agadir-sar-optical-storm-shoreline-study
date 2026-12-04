from __future__ import annotations
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'Results/QC/MultiEvent_PrePost_Visual_Review/candidate_QA_second_pass_assessment_FR.csv'
ROWS = [
    ('E0552','post','2019-02-26','Bande d’écume blanche et mobile au contact de la mer; les lignes candidates restent proches de la limite côtière visible.','CONSERVER_COMME_CANDIDAT_AVEC_RESERVE','Sensibilité au swash/écume; ne pas interpréter comme position morphologique validée.'),
    ('E0578','pre','2020-08-27','Le seuil NDWI-Otsu s’écarte nettement de la limite SCL sur le secteur sud; divergence méthodologique localisée.','CONSERVER_AVEC_CONTROLE_METHODE','Ne pas utiliser seul le segment NDWI-Otsu divergent; interpréter le consensus et l’incertitude de méthode.'),
    ('E0605','post','2022-04-24','Texture de surface marquée et classes SCL irrégulières près du rivage; la limite demeure globalement suivable.','CONSERVER_COMME_CANDIDAT_AVEC_RESERVE','Incertitude locale liée à la mer et au masque; aucune décision sur la morphologie.'),
    ('E0614','post','2022-11-20','Classes SCL nuageuses/inutilisables sur de larges portions; limites candidates traçables localement; support commun de 490 m.','CONSERVER_AVEC_RESERVE_DE_SUPPORT','Le support tombe sous le seuil de 500 m et doit être interprété avec la sensibilité spatiale.'),
    ('E0618','post','2023-03-05','Écume brillante le long de plusieurs portions; la transition optique peut suivre le swash.','CONSERVER_COMME_CANDIDAT_AVEC_RESERVE','Vérifier les segments exposés à l’écume; ne pas appeler le déplacement une érosion mesurée.'),
    ('E0630','pre','2023-10-26','Nuages sur la partie terrestre et près du littoral au nord; le reste de la ligne est globalement visible.','CONSERVER_AVEC_RESERVE_LOCALE','Contrôler le support valide et exclure les segments adjacents aux nuages si nécessaire.'),
    ('E0634','post','2024-02-25','La bande littorale est largement visible malgré des nuages près du bord supérieur; limite optique suivable sur la majeure partie du secteur.','CONSERVER_AVEC_RESERVE_LOCALE','Incertitude localisée au nord et écume; pas de validation de position.'),
    ('E0635','post','2024-03-11','Nuages sur le haut du secteur et texture de mer; une grande partie de la transition côtière reste visible, avec continuité à vérifier.','CONSERVER_AVEC_RESERVE_LOCALE','Vérifier l’accord des méthodes et le support des segments supérieur et méridional.'),
    ('E0639','post','2024-06-22','Couverture nuageuse importante sur le rivage; la ligne candidate visible est courte et le support pré/post commun n’est que de 90 m (10 rangées).','SUPPORT_INSUFFISANT_POUR_COMPARAISON_SPATIALE_FORTE','Conserver dans le jeu primaire descriptif déjà défini, mais ne pas fonder une interprétation d’événement sur cette ligne; rendre explicite la sensibilité avec support minimal ≥250 m.'),
    ('E0650','pre','2025-02-27','Nuages sur la mer et quelques portions terrestres; la limite côtière reste visible sur la plus grande partie de l’emprise.','CONSERVER_AVEC_RESERVE_LOCALE','Vérifier les segments voisins des nuages; maintien du statut de candidat optique.'),
    ('E0654','post','2025-05-03','Forte texture de houle/glint et SCL bruité sur l’eau; limites candidates globalement lisibles, mais accord de méthode localement à vérifier.','CONSERVER_COMME_CANDIDAT_AVEC_RESERVE','La texture et la divergence locale peuvent déplacer la transition; aucune sélection automatique de méthode.'),
    ('E0662','pre','2025-12-09','Bande d’écume côtière marquée; lignes candidates généralement proches de l’interface visible.','CONSERVER_COMME_CANDIDAT_AVEC_RESERVE','Sensibilité possible à la phase du swash; maintenir la distinction entre waterline et trait de côte morphologique.'),
]

def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['event_id','role','acquisition_date','second_pass_visual_finding','recommendation','interpretation_note'])
        writer.writerows(ROWS)
    print(f'Seconde revue visuelle consignée : {OUT}')
    print(f'Panneaux consignés : {len(ROWS)}; décisions formelles et résultats primaires inchangés.')

if __name__ == '__main__':
    main()
