# V1.6.13 · Rejeu des 414 interruptions MQTT

## Données et limites

Le relevé V1.6.12 couvre 17 450 s, 414 connexions et 414 erreurs MQTT, 61 impulsions non rapprochées sur la première voie. Sur les huit derniers événements, sept concernent mqtt_status et un mqtt_metadata. Les sept intervalles ont une moyenne de 42,392 s. Le texte des exceptions et la chronologie des 406 événements antérieurs ne sont pas disponibles.

Le script tests/test_replay414.py exécute la fonction supervise de chaque version. Il reconstitue une charge qui déclenche le défaut. Il ne rejoue pas des paquets capturés sur la carte. Horloge accélérée, surcoût synthétique de 180 ms à chaque appel du service local, deux appels et deux fois 40 ms supplémentaires par publication, 190 ms de connexion. Ces paramètres ont été choisis pour approcher la cadence observée. Le courtier principal, le Wi-Fi et les périphériques sont simulés. Le lecteur de restauration utilise une paire de sockets et le décodage du projet. Les 61 impulsions sont présentes dès le début sur une base fictive de 1 000.

## Résultats avant publication

| Programme | Temps simulé | Connexions | Erreurs | Premier index |
|---|---:|---:|---:|---|
| V1.6.12 sans panne injectée | 17 445,400 s | 414 | 414 | 1 061 local, publication bloquée |
| V1.6.13 même charge | 17 450,449 s | 1 | 0 | 1 061 publié |
| V1.6.13 avec 414 coupures injectées sur system/ip | 19 721,837 s | 415 | 414 attendues | 1 061 sans double ajout |

Sur V1.6.12 la limite globale a interrompu les 414 sessions pendant mqtt_status. Dernier intervalle de 42,430 s. Le mécanisme est reproduit en simulation, son attribution aux 414 événements physiques reste à confirmer.

Sur V1.6.13 la récupération retained avance avant le premier lot. Les délais de connexion, lecture et écriture restent actifs. Les services locaux reprennent la main après trois publications de données, nettoyage ou statut terminées. Les métadonnées passent après les statuts, au maximum trois clés par tour. Le cache est remis à zéro à la reconnexion pour republier les données retained. La dernière erreur est consultable dans mqtt.message sur /diagnostics.

## Reproduction

Utiliser Python 3.12 depuis la racine, dans des processus distincts. Pour le témoin, copier le même script dans tests du commit b660dfe5810d28d025d260b58ac0cc39da2f954d puis exécuter la première commande dans cette copie. Lancer les deux commandes sur V1.6.13.

```sh
python tests/test_replay414.py
FORCE414=1 python tests/test_replay414.py
```

18 scripts exécutés sur ordinateur. Les six scripts replay414, interactions, service168, wifi1611, parallel1612 et web1610 ainsi que le scénario forcé passent aussi sur le texte Python préparé pour mpy-cross 1.27.0. Les modules .mpy ont été compilés et les empreintes vérifiées. Essai sur ESP32 physique encore nécessaire.

Après mise à jour, contrôler la progression du premier index, checked et publish_mask avec le bit 1 présent, pending[0] revenu à zéro, ainsi que la stabilité de mqtt_connections et mqtt.errors. Ne pas initialiser manuellement la base ni supprimer les valeurs retained pour ce test.
