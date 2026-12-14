# V1.6.17 · Synchronisation mécanique

Depuis V1.6.16 avec OTA 2, vérifier MQTT et les index, arrêter les écoulements, se connecter puis actualiser Maintenance et lancer la mise à jour. Garder la page ouverte au premier plan. Après redémarrage, recharger et contrôler /state (version 1.6.17, ota.trial false) et les index avant de reprendre les écoulements. Voir [conditions de migration OTA 2](ota-1.6.16.md).

## Réglage par compteur

Dans Paramètres, choisir le coefficient, son unité et l’unité de sortie. Par exemple 0,250 L par impulsion avec une sortie en m³. Les conversions L ↔ m³ et Wh ↔ kWh sont disponibles. Les autres unités doivent rester identiques. Vérifier tout offset existant en cas de changement d’unité.

Saisir une correction signée ou utiliser la synchronisation sur une voie active vérifiée. Relever l’index mécanique dans l’unité de sortie juste avant de valider, puis cliquer sur Enregistrer en haut de page. Si possible, interrompre le débit entre lecture et enregistrement. La référence est prise quand la carte traite la demande, après le délai réseau. Chaque compteur est enregistré séparément.

L’offset remplace la correction précédente. Il vaut l’index saisi moins le nombre d’impulsions relevé sur la carte multiplié par le coefficient converti. Les impulsions suivantes continuent à s’ajouter. Les saisies ont trois décimales au maximum. Le calcul entier conserve les décimales supplémentaires nécessaires à la synchronisation et à la publication.

Les réglages antérieurs de meters.json sont repris avec offset nul et unité identique. Les nouveaux réglages sont écrits dans meters-v17.json. En cas de retour en V1.6.16, les anciens réglages s’appliquent. Les index bruts restent indépendants de la correction.

## MQTT

Pour chaque voie N, pulse/N/raw_count garde les impulsions, raw_total donne la quantité avant correction et value la quantité corrigée. Les métadonnées factor, input_unit, offset et unit décrivent le calcul. Une correction peut provoquer un saut de value dans les historiques. Utiliser raw_count pour calculer des consommations indépendantes des corrections.

## Vérification simulée

tests/sync1617.py simule 30 minutes, une expiration de session et 1 964 impulsions supplémentaires. À 2 190 impulsions de 0,001 m³, un relevé de 1 245,678 m³ donne un offset de 1 243,488 m³. Une impulsion pendant la sauvegarde donne 1 245,679 m³. tests/test_offsets1617.py et tests/test_network.py contrôlent la précision et la publication. tests/browser1616.py utilise l’interface de départ 1.6.16. Les tests logiciels ne mesurent pas la RAM ni les timings physiques de la carte.
