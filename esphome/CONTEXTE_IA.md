# CONTEXTE_IA — Energy Monitoring ESPHome
Version candidate : **V1.0.6** (ESPHome 2026.11.3, ESP-IDF).

## Matériel
- ESP32-WROOM-32D, carte HW-394, flash 4 Mo (CH340).
- JSY-MK-194G : 2 voies électriques, UART2 TX GPIO17 / RX GPIO16, 4800 bauds.
- 4 entrées de comptage impulsionnel GIANOLA : GPIO25, 26, 27, 32 (PCNT).
- Pas de FRAM dans cette version.

## Architecture
- Fichier de référence : `jsy2mqtt-test.yaml`; logique compteur et NVS : `compteur.h`; interface : `jsy-web.js`.
- ESPHome `web_server` version 3, JS embarqué via `js_include`.
- MQTT : racine de test `JSY-MK-194G-TEST`. Valeurs retained et compteurs 64 bits. `system/git_blob` n'est plus publié et un nettoyage retained est prévu à la migration.
- Première mise en service explicite ; pas de remise à zéro automatique en cas de perte d'état. Sauvegardes NVS, synchronisation retained et révisions protègent les index.
- Interface : Accueil, Électricité, Compteurs à impulsions, Paramétrage, resets individuels et global avec confirmation.
- Tension réseau affichée sous la fréquence, sous le titre Électricité. Moyenne des deux voies valides ; si une seule est valide, celle-ci est affichée ; sinon « Indisponible ». MQTT conserve les tensions des deux voies.

## Historique utile
- **V1.0.4** : mise en service et resets par voie/global ; protections NVS/MQTT.
- **V1.0.5** : titres « Energy Monitoring » et « Le module du Bebert », tension moyenne, retrait du topic `system/git_blob`.
- **V1.0.6** : fréquence et tension déplacées sous le titre Électricité ; calcul et comptage inchangés.

## Contraintes pour la suite
- Ne pas modifier sans demande explicite les GPIO, l'UART, la fréquence d'acquisition, les topics existants, les formats NVS, les index ou la logique de reset.
- Ne jamais publier `secrets.yaml`, identifiants Wi-Fi/MQTT, clés OTA ou données personnelles.
- Préserver `mqtt_root` de test et les retained pendant les essais ; pas d'effacement de Flash.
- Diff minimal ; publier uniquement les fichiers nécessaires. Expliquer clairement changements et tests.
- Les tests C++ des compteurs et les tests Python de l'interface passent en environnement simulé. **Compilation ESPHome complète et vérification OTA/matérielle restent à effectuer**.

## Tests locaux
```bash
g++ -std=c++17 -I. -Itests/stubs tests/test_reset.cpp -o /tmp/test_reset && /tmp/test_reset
g++ -std=c++17 -I. -Itests/stubs tests/test_cleanup.cpp -o /tmp/test_cleanup && /tmp/test_cleanup
python tests/test_ui.py
```
