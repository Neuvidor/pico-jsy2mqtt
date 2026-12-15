# JSY2MQTT · Reprise du développement ESP32

État du 15 décembre 2026 · Branche `esp32-micropython`. Garder le Pico sur `main`.

**V1.6.18 installée par USB et publiée en OTA 2.** Référence de comparaison avec incident réseau ouvert. **V1.6.19 à développer** après accord de lancement. Vérifier [le manifeste](ota-v2.json) et le [README](README.md) si la branche a évolué.

## Travail en contexte court

- Répondre en français, brièvement, pour écran mobile. Lire cette fiche puis les seuls fichiers utiles. Éviter les longs extraits, images et agents supplémentaires sans demande.
- Résumer les différences entre relevés, les échecs et les limites des tests. Actualiser cette fiche à chaque livraison. Conserver les détails dans les guides et tests.
- Ne jamais publier de secrets, de clés de session ou de configuration locale. Préserver les réglages et les index. Distinguer proposition, simulation, publication GitHub et validation sur carte.

## Repères matériels et logiciels

- HW-394 USB-C, ESP32-WROOM-32D, MicroPython 1.27.0. JSY-MK-194G, UART2 TX17/RX16, 4 800 bauds, adresse 1, LED GPIO2. Deux voies configurables avec inversion et gestion des valeurs négatives.
- Quatre entrées PCNT génériques sur GPIO 25, 26, 27, 32. Seule la première était active et vérifiée lors des essais. Journal RTC, sauvegarde NVS et rapprochement MQTT retained. FRAM envisagée. Préserver les impulsions en attente, ne jamais remettre un index inconnu à zéro.
- [Compteurs](docs/ota-1.6.17.md) — paramètres à trois décimales, conversion exacte et offset signé. Lire le compteur sur la carte au traitement de l’enregistrement. Test de référence avec 226 + 1 964 = 2 190 impulsions, puis une pendant l’écriture. MQTT conserve `pulse/N/raw_count`, `raw_total` et `value` corrigée.
- [Application](source/app.py) — supervision, Wi-Fi et MQTT. [Serveur HTTP](source/dashboard.py) et [interface](source/index.html) — consultation publique, écritures authentifiées. [Guide OTA 2](docs/ota-1.6.18.md) — deux emplacements, modules précompilés, SHA-256, reprise et retour arrière. Le chargeur USB reste hors lot OTA.

## Incident réseau V1.6.18

Deco X50 en points d’accès Ethernet, ESP32 en 2,4 GHz observé sur la borne Buanderie. Mesh désactivé pour ce client. Emplacement et alimentation inchangés. Le redémarrage et le changement de RSSI empêchent d’isoler l’effet du Mesh.

| Depuis le démarrage | Erreurs HTTP / requêtes | Erreurs MQTT | Minimum IDF libre | Minimum du plus grand bloc |
|---|---:|---:|---:|---:|
| 11 h 49 min 24 s | 0 / 22 | 1 | 25 612 o | 18 432 o |
| 11 h 52 min 39 s | 9 / 61 | 7 | 756 o | 232 o |
| 12 h 43 min 31 s | 97 / 221 | 29 | 680 o | 232 o |

- Ralentissements au login et lors de changements de couleurs. Reproduction sans login avec accueil ouvert et accès simultanés à `/health` et `/diagnostics`. Ping et mesures MQTT encore observés pendant une indisponibilité HTTP. Les deux instances MQTT Explorer constituent une observation distincte.
- Dernier relevé avec 96 erreurs d’écriture HTTP, 10 connexions MQTT, un reset Wi-Fi après `wifi_stalled`, puis HTTP accessible. IDF libre remonté à 30 612 o. Minimum MicroPython de 20 272 o. 63 500 lectures JSY valides, aucune erreur de persistance.
- Les minima sont cumulatifs. Le lien causal entre pression mémoire native, sockets TCP, erreurs HTTP et MQTT reste à établir. Les simulations V1.6.18 ont réussi sans reproduire cette panne physique. OTA réelle depuis V1.6.18 à valider.

## V1.6.19 · Ordre de travail proposé

1. **Mesurer avant de modifier.** Ajouter un `/diag` compact avec uptime, mémoire MicroPython, IDF libre et plus grand bloc actuels et minimaux, erreurs HTTP/MQTT/UART/stockage et resets Wi-Fi. Horodater les anomalies avec route et mémoire native. Garder les diagnostics complets.
2. **Réduire les échanges.** V1.6.18 traite un client à la fois et ferme chaque connexion. Alléger les rafraîchissements en conservant la compatibilité de `/live`. Charger les paramètres à l’ouverture puis sur changement de révision. Tester cache versionné, revalidation HTML et gzip sans mettre en cache les données privées, les API ou l’OTA. Vérifier la compatibilité du lot OTA 2 avant de séparer les fichiers. Mesurer le bénéfice du keep-alive avant adoption.
3. **Réguler la charge.** Essayer 2 s sur accueil, 5 s sur paramètres, 10 s sur maintenance, puis 5/10/30 s en cas d’erreur. Suspendre les lectures périodiques en arrière-plan et pendant l’OTA. Préserver le suivi du redémarrage. Tester la récupération HTTP seule, sous pression IDF, sans interrompre MQTT, PCNT ni Modbus.
4. **Cibler MQTT.** Actuellement, une couleur modifiée vide les caches et déclenche `sync_pending`. Éviter toute republication induite par couleur ou icône. Ne republier que les données affectées par les autres réglages. Garder l’annonce complète au démarrage et à la reconnexion.
5. **Valider avant publication.** Tester 1 000 actualisations, 100 logins/logouts, 100 changements de couleur, diagnostics simultanés, clients lents, pression IDF et coupures HTTP/OTA. Rejouer les reprises à 20 038 et 20 806 octets et les 1 964 impulsions. Automatiser un rapport court. Sur carte, comparer à charge identique et suivre 48 h. Éviter les écoulements pendant les redémarrages.

Pour une livraison autorisée, adapter les scripts [compilation](tools/build_mpy1618.py) et [manifeste](tools/manifest1618.py). Vérifier l’archive USB et les fichiers du commit avant de publier le manifeste OTA 2. Fournir une commande PowerShell USB sur une ligne avec commit figé et SHA-256.
