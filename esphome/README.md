# Energy Monitoring — ESPHome V1.0.6

## Installation (ESPHome 2026.11.3)

Depuis V1.0.5, remplacer uniquement `jsy-web.js` et `jsy2mqtt-test.yaml` (`compteur.h` est identique) dans `/config/esphome/`. Conserver `secrets.yaml` et les éventuels ajouts locaux au YAML (API, IP fixe, etc.). Vérifier la substitution `mqtt_root` avant mise à jour : le fichier fourni utilise `JSY-MK-194G-TEST`. Ne pas changer cette racine en cours de test. Ne pas effacer la Flash. Arrêter les écoulements, valider, compiler puis installer en OTA. Actualiser le navigateur avec Ctrl+F5.

## Nouveauté V1.0.6

- Fréquence et tension réseau placées sous le titre Électricité, avant les cartes JSY. Numéro de version WEB et MQTT synchronisé à 1.0.6. Aucun autre changement.

## Nouveautés V1.0.5

- Titre et onglet : Energy Monitoring. Bandeau : Le module du Bebert v1.0.5.
- Tension réseau moyenne calculée dans le navigateur, sous la fréquence ; si une seule voie fournit une mesure valide, utiliser cette valeur ; sinon afficher Indisponible. Les tensions MQTT individuelles restent inchangées.
- La version MQTT et le projet ESPHome passent à 1.0.5. Le compteur, les réglages, les resets et leurs clés de persistance sont inchangés.

## Comportement

- Un reset par voie et un bouton global (quatre voies, actives ou non). Confirmation WEB avant exécution. Le reset est refusé si la mise en service n'est pas terminée, MQTT n'est pas connecté depuis au moins 5 secondes, l'index est inconnu, ou un conflit/une erreur de stockage est détecté. Le global vérifie les quatre voies avant exécution ; les quatre sauvegardes NVS sont distinctes et ne constituent pas une transaction atomique. En cas d'échec, le résultat indique une exécution partielle/non confirmée.
- Lecture du PCNT juste avant la remise à zéro du cumul logiciel. Le cumul matériel et sa référence de lecture ne sont pas remis à zéro ; les fronts suivants restent comptés. Arrêter les écoulements pendant les resets, notamment le reset global. Coefficient, unités, offset, activation et alignement inchangés. L'index corrigé vaut l'offset à zéro impulsion si les paramètres sont valides.
- Les clés NVS et la structure Record restent identiques. Le reset conserve le jeton de lignée et incrémente la révision. Une paire retained cohérente plus ancienne de même lignée est ignorée, même si son index brut est supérieur ; une révision plus récente ou une autre lignée signale un conflit. Les deux messages doivent correspondre avant comparaison. Aucun nouveau topic MQTT. Les sauvegardes et métadonnées des voies connues désactivées sont désormais aussi actualisées pour que le reset global les couvre ; leur statut reste offline. Les valeurs dérivées invalides sont effacées du retained pour ne pas afficher une valeur périmée. V1.0.5 supprime `system/git_blob` : le firmware envoie une charge utile vide retained (QoS 1) lors de la migration et mémorise le retour positif de publication en NVS. Ce retour ne garantit pas la réception durable par le broker ; vérifier la disparition du topic dans MQTT Explorer, et effacer manuellement le retained si nécessaire. Ne pas modifier le préfixe pendant la migration. Les autres topics restent inchangés.
- Les quatre modifications (coefficient, unité d'impulsion, unité d'index, offset) sont directes, sans confirmation ni message de succès. Le contrôle de validité et les erreurs réelles restent visibles. Le nom est également modifié directement. Alignement, mise en service et inversion gardent les confirmations préexistantes.
- Tableaux à largeur flexible sur ordinateur (une ligne par voie à partir de 1200 px) ; cartes/champs étiquetés sur écran plus étroit. Pas de conteneur à défilement horizontal. L'accueil reste la vue par défaut.

## Limites

L'écriture NVS est vérifiée par retour de la fonction de sauvegarde. Une sauvegarde échouée peut être retentée par le cycle normal ; le résultat du reset n'est pas présenté comme confirmé dans ce cas. L'envoi MQTT est planifié par le cycle de 100 ms ; le retour de publication n'est pas une preuve de réception durable par le broker. Si la NVS disparaît avant que le broker ait reçu le nouveau couple index/révision, une restauration distante peut encore retrouver l'ancien index. Sans alimentation secourue et stockage externe, il n'existe pas de garantie absolue de conservation pendant une coupure. Ne pas rétrograder vers V1.0.3 après reset sans vérifier la cohérence du MQTT.

## Tests locaux réalisés pour V1.0.5 (hérités)

La V1.0.6 relance le test navigateur avec une assertion de l’ordre des éléments, ainsi que la vérification syntaxique JS. Les autres tests ci-dessous correspondent à V1.0.5. Le C++ est identique.

- `g++ -std=c++17 test_compteur.cpp -o test_compteur && ./test_compteur` : non-régression des calculs et 100 000 impulsions simulées.
- `g++ -std=c++17 -I. -Itests/stubs tests/test_reset.cpp -o test_reset && ./test_reset` : véritable logique C++ avec doublures NVS/MQTT, reset individuel, ancienne révision, redémarrage, nouvelles impulsions, erreur de stockage, quatre voies. Les doublures ne font pas partie du firmware.
- `node --check jsy-web.js` : syntaxe JavaScript.
- Test de migration MQTT simulé : réessai si publication refusée, arrêt des tentatives après acceptation. Aucun test sur broker réel.
- `python tests/test_ui.py` : Chromium/Playwright avec API simulée ; neuf largeurs de 360 à 1600 px, quatre modifications sans confirmation, deux commandes reset avec confirmation, titres et tension moyenne avec une ou deux valeurs, valeurs absentes et voie désactivée.
- YAML analysé syntaxiquement ; inventaire MQTT : seul git_blob supprimé et paramètres d'acquisition inchangés.

Compilation complète ESPHome/ESP-IDF non réalisée ici. Validation physique et OTA requises avant utilisation en production. Après installation : relever les index, tester un reset individuel et une impulsion, vérifier le retained, redémarrer, puis tester le reset global et les voies désactivées. Vérifier la restauration après reconnexion MQTT. Les paramètres et le préfixe doivent être identiques avant/après OTA.