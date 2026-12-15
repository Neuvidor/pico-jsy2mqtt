# pico-jsy2mqtt · ESP32 MicroPython V1.6.18 · JSY et quatre compteurs PCNT

Portage pour HW-394 USB-C avec ESP32-WROOM-32D. La version Pico reste sur [main](https://github.com/Neuvidor/pico-jsy2mqtt/tree/main).

## V1.6.18 · HTTP et OTA 2

[Guide de dépannage et tests](docs/ota-1.6.18.md) · [Archive USB](dist/JSY-1.6.18-USB.zip) · [Manifeste OTA 2](ota-v2.json)

Après une interruption persistante sur V1.6.16, privilégier la copie USB. Contrôler ensuite /health et /live.

## V1.6.17 · Synchronisation des compteurs et offsets

[Guide et tests](docs/ota-1.6.17.md) · [Manifeste OTA 2](ota-v2.json) · [Archive USB](dist/JSY-1.6.17-USB.zip)

Depuis la V1.6.16, utiliser Maintenance. La synchronisation lit le compteur au traitement de la demande d’enregistrement.


## V1.6.16 · Migration USB vers OTA 2

[Archive USB précompilée](dist/JSY-1.6.16-USB.zip) · [Installation, limites et tests](docs/ota-1.6.16.md) · [Manifeste OTA 2](ota-v2.json)

Une carte V1.6.14 ou V1.6.15 nécessite une installation USB pour remplacer le chargeur. Les mises à jour suivantes utilisent les modules précompilés, deux dossiers alternés et une reprise par blocs. Les sections antérieures décrivent les anciennes versions. Ne pas utiliser leurs commandes pour installer la V1.6.16.

## V1.6.15 · Paramètres en tableaux

Lecture libre, édition après connexion. Enregistrer applique les réglages JSY puis chaque compteur modifié, avec contrôle de concurrence et bilan en cas d’interruption. Les écritures sont successives. Annuler abandonne les changements locaux. Initialiser un index absent reste une opération séparée.

Coefficient de 0.000 à 9999.999 par pas de 0.001, zéro seulement si désactivé. Les anciennes valeurs hors plage sont conservées sans arrondi jusqu’à modification. Une ancienne version ne sait pas relire un coefficient nul. Remettre une valeur positive avant toute rétrogradation manuelle.

## Actualisation OTA sans connexion administrateur

Dans Maintenance, le bouton ↻ relit le manifeste depuis le navigateur sous 10 secondes maximum. En cas d’échec, la dernière vérification réussie reste visible dans la page et l’installation est désactivée. Seul un administrateur peut installer une version supérieure.

[Archive USB précompilée](dist/JSY-1.6.15-USB.zip) · [Rejeu des 414 interruptions et résultats](docs/rejeu-1.6.13.md)

Pour une carte déjà configurée en V1.6.14 sous MicroPython ESP32 1.27.0, extraire le ZIP puis lancer depuis le dossier extrait. Conserver boot.py, config.py et le journal. Fermer toute autre session série avant le transfert.

```powershell
py -m mpremote connect COM7 fs cp app.py channels.py dashboard.py index.html index_store.py meters.py modbus_lib.py ota.py pulses.py restore.py :/ + fs cp -r mpy1615 :/ + fs cp ota_boot.py main.py :/ + reset + repl
```

La version USB est en validation sur carte. La V1.6.15 est disponible en OTA. Le démarrage sur ESP32 après transfert OTA reste à valider. En cas de manque de mémoire au démarrage, utiliser l’archive USB précompilée. Le transfert OTA de sources seules ne livre pas le cache précompilé. Construction avec python tools/build_mpy1615.py et mpy-cross 1.27.0.

## V1.6.12 · Validation USB

[Audit, résultats et vérification sur carte](docs/audit-1.6.12.md) · [Archive USB ESP32 MicroPython 1.27](dist/JSY-1.6.12-USB.zip)

Sur la carte configurée, utiliser la procédure USB ci-dessous avec mpy1612. Le boot.py de cette archive retire la pause initiale de deux secondes. Conserver tout boot.py personnalisé. La publication OTA reste à la V1.6.11 pendant la qualification matérielle. Ne pas réinstaller une version plus ancienne depuis le navigateur.

## V1.6.11 · Récupération du Wi-Fi

[Archive USB précompilée](dist/JSY-1.6.11-USB.zip) pour ESP32 MicroPython 1.27.0 déjà configuré. Depuis le répertoire extrait, adapter COM7 au besoin.

```powershell
py -m mpremote connect COM7 fs cp app.py channels.py dashboard.py index.html index_store.py meters.py modbus_lib.py ota.py pulses.py restore.py :/ + fs cp -r mpy1611 :/ + fs cp ota_boot.py main.py :/ + reset + repl
```

Le lancement USB doit afficher BOOT import app mpy. Wi-Fi PM_NONE True confirme que la carte a accepté la désactivation de l’économie d’énergie Wi-Fi. Une ligne NET indique toutes les 30 s environ l’état de l’association, le RSSI, MQTT, les délais de connexion consécutifs, le nombre de relances radio et la RAM libre. Voir aussi /diagnostics, champs wifi et events. Le compteur resets du bloc wifi concerne uniquement la radio.

- Si le Wi-Fi se déclare connecté, une relance nécessite au moins trois connexions MQTT consécutives expirées (110), 45 s depuis le premier échec et aucune requête HTTP reconnue depuis 45 s. Il s’agit d’un indice indirect. Une panne isolée du broker peut provoquer une relance en l’absence de trafic HTTP. Seule une réponse PING MQTT validée réarme cette protection.
- Si l’association reste perdue pendant 120 s, une relance radio complète les tentatives de connexion habituelles. Les relances sont espacées de cinq minutes au minimum.
- La radio est désactivée pendant au moins 500 ms. Le programme continue à traiter les compteurs, leur journal et le Modbus entre les appels au pilote. La carte ne redémarre pas volontairement pendant cette procédure.

Construction avec python tools/build_mpy1611.py. Tests simulés dans tests/test_wifi1611.py, à confirmer sur matériel.

## V1.6.10 · Réseau et mémoire

[Archive USB précompilée](dist/JSY-1.6.10-USB.zip) pour MicroPython ESP32 1.27.0 déjà configuré. Décompresser puis lancer depuis le dossier extrait en adaptant COM7 si nécessaire.

```powershell
py -m mpremote connect COM7 fs cp app.py channels.py dashboard.py index.html index_store.py meters.py modbus_lib.py ota.py pulses.py restore.py :/ + fs cp -r mpy1610 :/ + fs cp ota_boot.py main.py :/ + reset + repl
```

Utiliser l’USB pour installer le lanceur et le cache mpy1610. La mise à jour OTA des sources seules ne fournit ni les modules précompilés ni la page GZIP. Conserver config.py et les index. Contrôler BOOT import app mpy sur la console. Le fichier index.html.gz est vérifié au démarrage avec la page originale et les modules. Le navigateur reçoit 9 812 octets avec gzip ou 27 612 octets en HTML brut.

Le service coopératif contrôle la mémoire environ toutes les 100 ms lorsqu’il tourne. Collecte après 5 s ou sous 20 Kio avec un minimum de 250 ms entre collectes anticipées. Ce seuil ne garantit pas un minimum de mémoire disponible. Une connexion HTTP vide est libérée après 1 s sans données. La tentative MQTT peut être reportée de 250 ms pendant un envoi HTTP. Les attentes MQTT continuent de servir les tâches locales.

Dans /diagnostics, rssi_dbm est échantillonné toutes les 5 s si disponible. events conserve en RAM les huit derniers incidents, avec les colonnes event_columns. Le temps est relatif au démarrage. Aucun enregistrement supplémentaire dans la mémoire flash.

Reconstruction avec python tools/build_mpy1610.py et mpy-cross 1.27.0 puis python tests/test_web1610.py. Essais sur ordinateur, validation physique à réaliser.

## V1.6.9 · Chargement de la page Web

[Archive USB précompilée](dist/JSY-1.6.9-USB.zip) pour une carte déjà configurée. Depuis la V1.6.8, utiliser la procédure USB ci-dessous avec le dossier **mpy169** et les fichiers de la V1.6.9. Conserver la configuration et les sauvegardes. Le dossier mpy168 peut rester en place.

Le serveur envoie jusqu’à quatre fragments de 1 024 octets par passage, avec un contrôle du temps écoulé avant chaque fragment (12 ms). Une écriture partielle reprend au premier octet restant. La réception de la requête est limitée à 4 s, la période sans progression pendant l’envoi à 5 s et la connexion entière à 20 s. Les limites sont contrôlées à chaque passage. Le champ http_previous de /diagnostics décrit le dernier transfert terminé, avec sa route, sa durée, le nombre d’octets envoyés en incluant les en-têtes et le résultat.

Reconstruction avec python tools/build_mpy169.py et mpy-cross 1.27.0. Le script tests/test_http169.py vérifie la réception complète de la page et de /state, les écritures partielles et les délais. Avec 170 ms simulées entre passages, la page de 27 612 octets est transmise en entier contre 10 240 octets avec la V1.6.8. Essais locaux, à confirmer sur ESP32 physique.

## V1.6.8 · JSY, sauvegardes et serveur Web coopératifs

[Archive USB précompilée pour MicroPython 1.27](dist/JSY-1.6.8-USB.zip). Depuis une carte déjà configurée en V1.6.7, relever les index et suspendre les écoulements pendant le transfert. Conserver boot.py, config.py, les réglages, les index et la NVS. Extraire le ZIP puis copier les dix fichiers applicatifs et le dossier mpy168 à la racine. Terminer par ota_boot.py et main.py. Ne pas formater la carte. Vérifier BOOT import app mpy après le redémarrage. L'ancien dossier mpy167 peut rester en place. L'OTA seule installe les sources et ne met pas à jour le lanceur USB ni les modules précompilés.

- La liaison JSY fonctionne par étapes. Le pilote lit au plus 96 octets par passage. Il utilise le dernier réglage mémorisé ou, à défaut, 4 800 bauds et l'adresse 1. Après 30 s d'échecs continus il reprend le balayage. Deux réponses valides consécutives permettent la mémorisation. Les messages répétés à chaque réponse absente sont supprimés.
- Les signaux GPIO et Timer demandent une sauvegarde dans la boucle coopérative. Le PCNT continue de compter. Une variation isolée déclenche le traitement au passage suivant. Les fronts rapprochés peuvent être regroupés dans un cumul. Une perte d'alimentation avant le commit reste susceptible de perdre les impulsions encore en attente. Le contrôle de séquence sans changement n'effectue plus de CRC. Les enregistrements restent contrôlés au chargement et à l'écriture.
- Le serveur HTTP traite un client à la fois, par fragments de 512 octets en réception et 1 024 en émission. Délai total de 2 s. Les transferts de la page HTML utilisent un fichier ouvert par requête et une lecture progressive. Le JSON et les opérations sur les fichiers restent synchrones.
- Le budget cumulé MQTT de 8 s déduit le temps des services locaux appelés depuis les attentes réseau, avec une limite globale de 12 s vérifiée à chaque rappel. Les délais propres aux sockets restent en temps réel. Une erreur pendant la publication de la version ferme la session. Ces limites ne garantissent pas la durée maximale d'un cycle du programme.

### Contrôle après installation

Dans /diagnostics, examiner uart.requests, valid, timeouts, crc_errors, incomplete, exceptions, io_errors, rx_bytes, last_ms, mean_ms et max_ms. Les durées UART portent sur les réponses valides. Une absence de réponse ne se confond pas avec un CRC invalide. Les durées stages.http et stages.modbus mesurent des passages du service. http.max_ms porte sur une requête complète. Comparer les erreurs MQTT, la RAM après collecte et les index avec les relevés de départ sur une durée comparable.

Pour reconstruire depuis la racine avec mpy-cross 1.27.0, exécuter python tools/build_mpy168.py. Le test tests/test_service168.py combine une horloge simulée, des sockets locales, un JSY muet, une impulsion et une requête HTTP fragmentée. Les chronométrages sur HW-394 restent à mesurer.

## V1.6.7 · Démarrage sur ESP32-WROOM-32D

[Archive USB pour une carte déjà configurée en V1.6.6](dist/JSY-1.6.7-USB.zip). Cette version instrumente le démarrage. La cause de l'arrêt de la V1.6.6 reste à établir sur la carte physique.

### Installation de secours par USB

1. Relever les index, éviter les écoulements pendant l'arrêt et sauvegarder le contenu de la carte. Vérifier l'espace libre. Ne pas formater la Flash ni effacer la NVS.
2. Décompresser l'archive sur le PC. Dans Thonny, interrompre le programme. Copier les fichiers applicatifs à la racine de l'ESP32 puis le dossier entier **mpy167** à la racine, en conservant son nom. Transférer **ota_boot.py** et **main.py** en dernier. Ne pas redémarrer pendant la copie.
3. Conserver **boot.py**, **config.py**, les fichiers de réglage, les index et le marqueur. L'archive est une mise à niveau et ne contient aucun identifiant. Le branchement de référence reste TX17, RX16, LED2 et PCNT sur 25, 26, 27, 32.
4. Redémarrer avec la console ouverte. Rechercher **BOOT import app mpy**, les quatre lignes **PCNT OK**, puis **BOOT wifi_ready** et **BOOT supervise**. Vérifier ensuite le Wi-Fi, MQTT, la page Web et chaque index. En cas d'arrêt, conserver la sortie depuis BOOT main, y compris le traceback éventuel.

Les traces donnent les octets libres et alloués après collecte, le plus grand bloc ESP-IDF disponible pour les données, et le résumé MicroPython à trois étapes. Les deux allocateurs se recouvrent en partie. Ne pas additionner ces grandeurs. Le dernier repère indique la phase à examiner. La supervision peut être atteinte avant que le Wi-Fi ou MQTT soient connectés.

### Compilation et OTA

Le lanceur vérifie les empreintes des neuf sources et des neuf modules bytecode après la récupération OTA. Une divergence, un dossier incomplet ou une autre version majeure ou mineure de MicroPython entraîne le chargement des sources. Le mode **py** reste disponible. Les mises à jour OTA changent les dix fichiers habituels et ne remplacent ni le lanceur USB ni le cache. Une carte mise à jour uniquement par OTA n'obtient donc pas la précompilation. Retirer le dossier mpy167 permet de forcer le mode source au démarrage suivant.

Le profil précompilé utilise le réseau coopératif et exclut une partie du code synchrone de simulation. Les sources conservent cet adaptateur pour les tests. Les modules volumineux sont chargés avant activation du Wi-Fi. Le gestionnaire de transfert OTA est chargé à la première action OTA authentifiée. La taille des .mpy ne mesure pas la RAM disponible sur ESP32.

Reconstruction avec Python 3, depuis la racine du dépôt, sur une copie avec fins de ligne LF.

```sh
python -m pip install mpy-cross==1.27.0.post2
python tools/build_mpy167.py
python tests/test_boot167.py
```

Validation hors carte sous MicroPython 1.27.0 WebAssembly avec pilotes simulés jusqu'à l'entrée de la boucle réseau. Les budgets mémoire, le PCNT, les interruptions et la stabilité Wi-Fi doivent être vérifiés sur le HW-394 réel.

## Câblage de l’ESP32, des quatre GIOANOLA et du JSY

[Schéma complet et contrôles de mise en service (PDF, 3 pages)](docs/cablage/ESP32-GIOANOLA-JSY.pdf)

Exemple pour quatre GIOANOLA USLF-20 à contact sec (1 impulsion par litre), un ESP32 HW-394 et un JSY-MK-194G. Suivre les marquages des bornes sur chaque appareil. Les dessins indiquent les connexions électriques, sans reproduire la disposition physique des broches.

- [Alimentation USB-C, UART et quatre contacts Reed](docs/cablage/ESP32-cablage.png)
- [Référence 230 V et transformateurs de courant CT1 et CT2](docs/cablage/JSY-mesure.png)

**Sécurité** — Faire réaliser la partie secteur par un électricien qualifié après consignation de toutes les sources et vérification de l’absence de tension. Ne jamais ouvrir le secondaire d’un tore de courant lorsque son primaire est parcouru par un courant.

### Filtrage anti-rebond des quatre GIOANOLA

**Choix conseillé : 3 composants par voie.** Les trois variantes ci-dessous sont compatibles avec les GPIO25, 26, 27 et 32 et le comptage PCNT sur front descendant (rappel interne activé, filtre de 1 023 cycles à 80 MHz, soit 12,79 µs). Le PCNT seul ne filtre pas les rebonds mécaniques de plusieurs millisecondes.

#### Câblage par voie

```text
         +3,3 V
            |
           R1 (facultative)
            |
            +----- R2 -----+------ GPIO ESP32
            |              |
         Contact         C1 (+)
           Reed            |
            |             GND
           GND
```

C2, si présent, se branche en parallèle de C1 entre GPIO et GND. Le signe + de C1 électrolytique va au GPIO. En variante 2 composants, supprimer R1 (laisser la branche vers 3,3 V ouverte) : le rappel interne de l'ESP32 assure la polarisation. Répéter le montage pour chaque entrée ; seuls les rails d'alimentation sont communs.

| Composant | 2 composants | 3 composants (conseillé) | 4 composants |
|---|---:|---:|---:|
| R1, rappel externe | — | 3,3 kΩ | 3,3 kΩ |
| R2, série | 2,2 kΩ | 2,2 kΩ | 2,2 kΩ |
| C1, électrolytique | 2,2 µF | 4,7 µF | 4,7 µF |
| C2, céramique 104 | — | — | 100 nF |
| Total pour 4 voies | 8 | 12 | 16 |

R2 limite le courant de décharge de C1 dans le Reed (environ 1,5 mA initialement, hors courant de R1). R1 abaisse l'impédance de la ligne et accélère le réarmement ; C1 filtre les rebonds ; C2 améliore potentiellement le filtrage HF.

#### Performances nominales

À 3,3 V, rappel interne typique de 45 kΩ, contact idéal, condensateurs idéaux. Seuils garantis ESP32 : état bas ≤ 0,825 V et haut ≥ 2,475 V ([fiche Espressif, §5.3](https://documentation.espressif.com/ESP32_datasheet_en.pdf)). Les temps ci-dessous partent d'un état stabilisé.

| Paramètre | 2 comp. | 3 comp. | 4 comp. |
|---|---:|---:|---:|
| Courant Reed fermé | 0,070 mA | 1,070 mA | 1,070 mA |
| Tension GPIO basse | 0,154 V | 0,154 V | 0,154 V |
| Constante RC à la fermeture | 4,61 ms | 9,86 ms | 10,07 ms |
| Constante RC à l'ouverture | 99,0 ms | 23,0 ms | 23,5 ms |
| Temps vers état bas garanti | 7,1 ms | 15,2 ms | 15,6 ms |
| Temps vers état haut garanti | 132,5 ms | 30,8 ms | 31,5 ms |

La variante 3 offre un courant permanent environ 15 fois supérieur, une constante RC à la fermeture 2,14 fois supérieure et un réarmement 4,3 fois plus rapide que la variante 2. La variante 4 n'augmente la capacité et les constantes RC que de 2,13 % par rapport à la variante 3. Ces délais ne sont pas des durées de rejet garanties : le seuil réel de commutation, les tolérances et les rebonds successifs interviennent.

#### Atténuation des parasites sur le câble

Atténuation positive en dB entre le nœud du contact (avant R2, tension parasite imposée) et le GPIO. Modèle illustratif non idéal : ESR/ESL de C1 = 2 Ω/20 nH, C2 = 0,1 Ω/10 nH. Valeurs supposées, non mesurées ; câblage, protections d'entrée et couplages directs non modélisés.

| Fréquence | 2 comp. | 3 comp. | 4 comp. |
|---|---:|---:|---:|
| 50 Hz | 5,3 dB | 10,7 dB | 10,8 dB |
| 1 kHz | 29,7 dB | 36,3 dB | 36,4 dB |
| 10 kHz | 49,4 dB | 55,0 dB | 55,2 dB |
| 100 kHz | 60,3 dB | 60,7 dB | 61,0 dB |
| 1 MHz | 60,8 dB | 60,8 dB | 65,2 dB |
| 10 MHz | 59,4 dB | 59,4 dB | 74,5 dB |

Calcul reproductible : Z(C) = ESR + j(2πf·ESL − 1/(2πf·C)) ; Y = 1/45 000 + 1/Z(C1) [+ 1/Z(C2)] ; atténuation = 20·log10(|1 + 2 200·Y|). R1 charge la source du parasite mais n'intervient pas dans ce transfert à tension imposée. Avec des condensateurs idéaux, l'ajout de C2 ne peut apporter que 0,18 dB de gain asymptotique ; son intérêt HF réel dépend des parasites des composants.

- **2 composants** : montage minimal, adapté à une liaison peu perturbée après validation ; rappel interne faible, réarmement lent.
- **3 composants** : compromis recommandé ; à 1 kHz, environ 6,6 dB de gain sur la variante 2 (15,4 mV contre 32,8 mV au GPIO pour 1 V injecté).
- **4 composants** : option HF ; dans ce modèle, gain supplémentaire de 4,4 dB à 1 MHz (0,55 contre 0,91 mV) et 15,1 dB à 10 MHz (0,19 contre 1,07 mV), soit environ 40 % et 82 % de réduction d'amplitude. Aucun gain CEM global garanti.

#### Mise en service

Installer les filtres près de l'ESP32, utiliser une paire torsadée par contact et éloigner les câbles de mesure du secteur. Ne jamais injecter de tension externe sur le GPIO. Vérifier la durée réelle des états ouvert/fermé et les rebonds du Reed à l'oscilloscope si possible. Comparer les index PCNT et mécaniques à très faible débit, au débit maximal prévu et sans débit avec les équipements électriques en fonctionnement ; vérifier l'absence de doubles comptages ou d'impulsions perdues. Tester aussi le démarrage contact ouvert et fermé. Si des erreurs persistent malgré le câblage, envisager un conditionnement à hystérésis (trigger de Schmitt) et adapter le front PCNT si nécessaire.

Ces variantes sont des propositions calculées, non qualifiées sur le matériel réel. La durée minimale des impulsions et les caractéristiques exactes des condensateurs doivent être vérifiées. Aucune modification du firmware nécessaire pour les trois variantes passives.

Ancien montage 10 kΩ / 1 kΩ / 4,7 µF, conservé pour référence : [PDF](docs/cablage/Antirebond-GIOANOLA.pdf) · [PNG](docs/cablage/Antirebond-GIOANOLA.png). Ces dessins ne représentent pas les nouvelles variantes.

## V1.6.6 · Réseau coopératif et correction GPIO

Correctif prioritaire suite aux traces matérielles du 14/12/2026 : watchdog confirmé et interruption de la connexion MQTT secondaire dans umqtt/simple.py. En production, les deux sessions MQTT 3.1.1 utilisent maintenant un transport TCP non bloquant (socket.setblocking(False), poll(0), gestion des écritures/lectures partielles). CONNECT + CONNACK bornés à 3 s, délai de publication/PUBACK 750 ms, lecture de restauration 350 ms, budget réseau cumulé 8 s. Pendant les attentes, le service local fait avancer le PCNT/journal NVS, l'acquisition JSY et le HTTP (contrôle toutes les 75 ms lorsque possible). Pas de thread ni d'alimentation du watchdog pendant une attente réseau. Un lot interrompu est rejoué après reconnexion avec les caches réinitialisés; les index gardent QoS1 et leurs révisions. Une modification de configuration pendant un lot force une resynchronisation. Wi-Fi et MQTT réessayés avec temporisation progressive jusqu'à 30 s; une association Wi-Fi restée en cours au-delà de 30 s peut être relancée; aucune attente Wi-Fi de 10 s ni sommeil MQTT de 10 s en production. Pour exclure une résolution DNS bloquante, MQTT_BROKER doit être une adresse IPv4 numérique (installation actuelle compatible); aucun identifiant modifié.

HTTP : délai total de 2 s par connexion, sockets non bloquantes, reprise des écritures partielles, Content-Length explicite, pas de deuxième réponse après un envoi partiel. Le service reste coopératif : l'acquisition Modbus, la NVS, les traitements HTTP et les opérations OTA ne sont pas préemptibles; les délais réseau ne sont pas une garantie de latence temps réel. Mémorisation de baudrate et ID JSY dans jsy-link.json après deux réponses CRC valides consécutives; en cas de trois échecs, reprise du scan. Pas de nouvelle configuration requise.

Correction de compatibilité physique ESP32 MicroPython 1.27 : Pin.irq ne reçoit plus hard=False (callbacks soft natifs ESP32). NVS, RTC, contrôle 250 ms, format J6, topics MQTT, lanceur OTA et watchdog 60 s inchangés. Le chemin historique synchrone est conservé comme adaptateur de tests pour comparer le protocole précédent; le chemin coopératif est activé au démarrage réel. Les tests incluent le chemin coopératif complet simulé et un échange TCP local sous MicroPython Unix. L'endurance et la latence sur la carte restent à mesurer.

## V1.6.5 · Instrumentation de fiabilité

Étape 1 du plan de fiabilisation : sans modification du protocole MQTT, du journal NVS, de la fréquence PCNT ni du watchdog 60 s. /state.health reste compact et expose RAM après GC, durée GC maximale, dernière phase lente, durée, étape et errno de la dernière erreur MQTT et nombre d'erreurs HTTP. GET /diagnostics (LAN, lecture seule) fournit des statistiques bornées par phase : appels, dernière durée, maximum, nombre de dépassements de 1 s (hors démarrage et sommeil volontaire). MQTT connect/version/restore/ping/nettoyage/mesures/métadonnées/statuts sont séparés; Modbus, HTTP, NVS, GC, OTA et Wi-Fi également. Le journal indique appels de persistance, échecs, dernière durée et maximum (y compris callbacks). Le serveur HTTP compte connexions traitées, erreurs, requêtes vides et écritures partielles; dernière route connue, statut, type d'erreur et errno, sans contenu utilisateur ni jeton.

Statistiques RAM bornées (24 phases, 4 compteurs 32 bits par phase; aucun historique croissant). Un événement lent achevé est sauvegardé dans last-slow.json au plus toutes les 5 minutes, seulement si un événement a eu lieu; last-error.json conserve les erreurs fatales comme avant. Une coupure franche ou un watchdog pendant un appel bloqué ne permet pas de garantir l'identification de la dernière phase exacte : DEBUG_STAGE=True optionnel dans config.py trace chaque entrée de phase sur USB pour un diagnostic ciblé; désactivé par défaut. La fragmentation exacte du tas n'est pas mesurée : observer la RAM après GC et utiliser micropython.mem_info(1) en console en cas de suspicion, plutôt que d'allouer un gros bloc de test pendant le service. Les durées de phase sont des temps muraux, incluant les callbacks et préemptions; les compteurs d'une phase en cours sont consolidés au passage suivant. Les diagnostics ne prétendent pas résoudre les blocages réseau ni certifier la stabilité matérielle.

Exemple PowerShell (lecture seule): `Invoke-RestMethod "http://192.168.1.228/diagnostics" | ConvertTo-Json -Depth 10`.

## V1.6.4 · Sauvegarde NVS à chaque changement

Sur ESP32 avec stockage RTC, la mémoire Flash non volatile est maintenant utilisée via esp32.NVS (namespace jsy-pulse, clés idx0/idx1), deux blobs J6 alternés de 90 octets avec CRC16, commit explicite et relecture. Le callback soft GPIO déclenche la sauvegarde dès qu'un index change; le Timer 0 contrôle les quatre PCNT toutes les 250 ms et rattrape les fronts en attente. Un appel de secours dans la boucle principale assure également le rattrapage. Aucun commit si la séquence locale n'a pas changé, sauf première sauvegarde ou double copie lors du rapprochement. Les écritures ne sont pas exécutées en IRQ dure. Un verrou exclut les écritures concurrentes et préserve le PCNT matériel. Plusieurs impulsions rapprochées peuvent être regroupées dans un seul instantané; 250 ms est une cadence de contrôle, pas une garantie de latence maximale en cas de blocage/GC/commit. Une coupure avant commit peut toujours perdre les derniers fronts. Ne pas effacer NVS au flashage du firmware.

Migration: choisir l'enregistrement valide le plus récent par séquence entre RTC, NVS et les fichiers V1.6.3, jamais les additionner. Les fichiers sont conservés et mis à jour en double avant publication d'une base rapprochée et avant OTA pour faciliter le retour arrière vers V1.6.3. Les écritures courantes passent uniquement par NVS. Un rollback après une coupure pendant l'essai OTA peut néanmoins ne pas reprendre toutes les impulsions de la version d'essai si MQTT/RTC est absent; arrêter les écoulements pendant les mises à jour. FRAM si installée reste prioritaire et sauvegarde par impulsion. Si NVS ne peut être ouverte, le comptage reste opérationnel et la sauvegarde fichier 5 min est utilisée en mode dégradé explicitement signalé (aucun effacement ni zéro automatique). Si un commit NVS échoue, nouvelle tentative au prochain contrôle, sans effacer l'autre copie; l'index Web reste disponible. La publication d'un rapprochement reste interdite jusqu'à sa sauvegarde durable.

Diagnostics /state.journal: nonvolatile_mode (nvs/flash/fram), nonvolatile_seq, nonvolatile_pending, flash_writes (écritures logiques confirmées depuis boot), flash_error, storage_warning. La NVS répartit l'usure mais le nombre d'effacements physiques dépend de la taille de partition, du nombre de blobs et du débit cumulé des quatre entrées. Pas de garantie de durée de vie ni de zéro perte sur coupure franche. Aucune modification du firmware, du câblage, de config.py ni des topics MQTT.

## V1.6.3 · Index locaux autonomes

Le PCNT et le journal local continuent sans MQTT. L'accueil utilise immédiatement l'index RTC, FRAM ou Flash disponible, sans attendre la lecture du broker. Une base non encore rapprochée est affichée comme provisoire; si aucune base n'est disponible, le cumul est explicitement inconnu et les impulsions locales sont visibles. Aucun faux zéro. La publication MQTT reste protégée tant que la comparaison des retained n'est pas achevée, pour ne jamais écraser une base distante plus récente. Une paire retained raw_count + revision valide peut restaurer sa propre voie même si la lecture globale expire; une absence ou un index partiel n'est jamais déduit d'un scan interrompu. La session secondaire est lue par étapes coopératives (une trame par passage; connexion bornée à 3 s, délai socket 350 ms, fenêtre de scan 20 s), sans thread. Une connexion lente peut encore retarder brièvement le service HTTP.

Avec RTC, sauvegarde de l'enregistrement J6 CRC16 dans deux fichiers alternés pulse-index-0.bin et pulse-index-1.bin toutes les 5 minutes, uniquement si modifié, et lors de la première validation d'index, avant effacement retained d'une voie désactivée et avant OTA. Vérification après écriture; l'autre copie reste intacte. Récupération du dernier enregistrement valide par séquence, sans addition RTC + Flash. La comparaison MQTT utilise la base sauvegardée et ajoute les impulsions locales une seule fois; elle est sauvegardée et vérifiée dans les deux copies Flash avant republication, pour protéger contre une coupure entre rapprochement et MQTT. En cas d'échec Flash à cette étape, la publication des index est différée. FRAM reste le support durable par impulsion. Aucun changement de topics, de config.py ni du lanceur OTA. En cas de coupure simultanée MQTT et alimentation, les impulsions non sauvegardées depuis le dernier checkpoint Flash peuvent être perdues; Flash toutes les 5 min n'est pas une garantie de conservation à chaque litre. Une sauvegarde antérieure à l'installation ne peut pas être reconstituée sans index local ou MQTT.

La maintenance accepte une base locale non endommagée même sans rapprochement MQTT, si MQTT est connecté et la sauvegarde Flash est saine; le transfert OTA de l'ancienne V1.6.2 reste soumis à son ancien verrou. L'index affiché peut être corrigé à la hausse au rapprochement; une base inconnue nécessite récupération distante ou saisie explicite après absence confirmée. Diagnostic /state.journal: local_mask, publish_mask, local_source, flash_valid, flash_pending, flash_error, flash_writes, flash_interval_s. Pas d'alerte "Attente MQTT" sur l'accueil.

## V1.6.2 · Robustesse et voies désactivées

L'OTA et la validation de démarrage utilisent le masque des voies Pulse actives (0 à 15), et non systématiquement 15. Une voie désactivée sans index ne bloque plus la maintenance ni les autres voies. La restauration interroge tous les index une fois à la reconnexion si nécessaire, puis toutes les 30 s si une voie active reste en attente. Une voie inconnue peut être désactivée sans supprimer une éventuelle sauvegarde non vérifiée. Après réactivation, si une lecture complète du broker confirme l'absence de tout index et qu'aucune base locale n'existe, Paramètres permet une initialisation explicite de la base brute au démarrage; les impulsions en attente sont ajoutées. Jamais de zéro implicite sur une installation déjà commissionnée. La RTC seule ne garantit pas la conservation des impulsions non publiées lors d'une coupure secteur; FRAM nécessaire pour cette exigence, hors fronts pendant arrêt.

Watchdog ESP32 60 s alimenté exclusivement par la progression de la boucle, y compris les tentatives réseau et le service Web hors MQTT. Timeout explicite MQTT après connect. Collecte RAM périodique (30 s), suivi RAM libre/minimum observé, durée maximale entre points de progression, nombre de connexions et cause du reset dans /state.health, sans nouveau menu ni topic. Exception fatale: trace bornée last-error.json (type, étape, version), redémarrage matériel; en essai OTA, laisser le lanceur gérer le rollback. Une expiration watchdog ne permet pas de sauvegarder l'étape exacte en flash; la cause de reset reste observable. Traces MQTT par valeur désactivées par défaut (DEBUG_MQTT=True optionnel dans config.py). Aucun changement du lanceur OTA ni du firmware. La boucle reste coopérative; le watchdog ne garantit pas l'absence d'une perte d'impulsion au redémarrage.

Transition V1.6.0/1.6.1: leur contrôle OTA exige encore les quatre index. Pour installer V1.6.2, transférer les fichiers applicatifs du manifeste par USB sans effacer la Flash ni les paramètres, ou restaurer une dernière fois les quatre index réels sur MQTT avant OTA. Ne jamais inventer un index zéro. Après V1.6.2, aucune manipulation MQTT n'est requise pour une voie désactivée. Les tests de simulation ne remplacent pas la validation MicroPython ESP32 et l'endurance physique.

## V1.6.1 · Affichage électrique

Suppression des indications directionnelles Import/Export sous la puissance. Les index restent visibles sous les libellés Énergie + et Énergie −. Aucun changement de mesure, de configuration ni de topic MQTT.

## V1.6.0 · Interface et resynchronisation MQTT

Accueil en lecture seule, Paramètres (six voies), Maintenance, Login/Logout. Le mot de passe WEB_EDIT_KEY reste dans config.py ; une connexion délivre un jeton aléatoire en RAM, transmis dans X-Session. Une session à la fois, expiration après 30 min sans requête administrative, déconnexion au redémarrage ou Logout, cinq échecs de connexion imposent 30 s d'attente. La lecture /state ne prolonge pas la session. HTTP non chiffré : LAN de confiance exclusivement. Les écritures sans session sont refusées.

Voies électriques : activation, nom, inversion, autorisation des valeurs négatives, icône, couleur. Import/Export fixes. Après inversion, une puissance négative est ramenée à 0 si l'option est décochée, sans modifier les index énergétiques. Les anciens réglages channels.json sont lus et migrés en mémoire ; le premier enregistrement écrit channels-v16.json (avec sauvegarde .bak), afin de laisser l'ancien fichier intact pour un rollback V1.5. Les libellés historiques sont ignorés, les négatifs restent autorisés par défaut. Les paramètres pulse restent dans meters.json ; coefficient décimal exact, unité, nom, icône, couleur, activation.

Après tout changement enregistré, les caches sont réinitialisés et toutes les mesures disponibles des voies actives, les métadonnées et les états sont republiés retained. Si MQTT est absent, la resynchronisation est effectuée à la reconnexion. Aucun nouveau topic public. Les mesures indisponibles ne sont pas inventées ; l'état de la liaison indique leur absence.

Une voie désactivée est absente de l'accueil et ses retained sont effacés individuellement (y compris les anciens count/total pour pulse). Le comptage PCNT et le journal continuent. L'effacement d'une voie pulse n'est exécuté qu'après restauration confirmée de son index, pour éviter de détruire la seule copie ; une désactivation nouvellement demandée avant restauration est refusée. Le statut commun pulse/status porte sur les voies actives. Sans FRAM, une coupure d'alimentation peut faire perdre l'index d'une voie désactivée, et une reprise sans base n'est pas initialisée à zéro automatiquement. Réactiver puis renseigner l'index brut réel sur pulse/N/raw_count retained si nécessaire (ne pas inventer un zéro) ; les quatre index doivent toujours être confirmés avant OTA, même si certaines voies sont désactivées. Un rollback V1.5 relit les anciens paramètres électriques et interprète l'activation pulse comme un simple masquage Web ; contrôler les paramètres et les index après rollback.

Maintenance : recherche de version GitHub à l'ouverture, un bouton si une version strictement plus récente existe, réservé à une session authentifiée. Barre et pourcentage d'octets reçus ; 100 % signifie transfert achevé, pas installation validée. SHA-256, préparation, redémarrage et validation OTA existants sont conservés. Arrêter les écoulements avant toute mise à jour ; garder le navigateur ouvert. Le retour arrière automatique est conservé. Pas de modification du lanceur OTA ni de config.py. La validation sur matériel reste nécessaire.

## V1.5.1 · Noms des index d'impulsions

Les 51 topics restent disponibles. Seuls huit chemins publics changent (quatre compteurs) :

- `pulse/N/count` devient `pulse/N/raw_count` : nombre brut entier d'impulsions.
- `pulse/N/total` devient `pulse/N/value` : index converti avec le coefficient, dans l'unité publiée.

Exemple : raw_count = 1250, factor = 0.25, value = 312.50, unit = L.
Les clés internes et le journal ne changent pas. QoS 1, retained et ordre revision → raw_count → value sont conservés. Le client de restauration lit les 4 raw_count, les 4 revision, les 4 anciens count et system/version. Autoriser ces lectures dans les ACL. Si raw_count est absent, l'ancien count est utilisé ; si présent, il prime sur count, même s'il est invalide. La révision reste une seconde source de restauration, sans changement de format. Aucun ancien total n'est lu.

Avant OTA : relever les quatre index, conserver le préfixe et les fichiers locaux, arrêter le débit. Adapter les consommateurs. Après validation, les 8 anciens retained count/total peuvent être effacés individuellement (payload vide retained), jamais les nouvelles valeurs ni revision. Ils ne sont plus publiés en V1.5.1. En cas de retour V1.5.0, les révisions communes permettent de retrouver les index ; contrôler les quatre index et les anciens retained avant le retour, puis réadapter les consommateurs. Aucun effacement automatique.

La section V1.5.0 ci-dessous est historique pour count et total.

## V1.5.0 · Arborescence MQTT et métadonnées

Le préfixe `MQTT_TOPIC_BASE` (par défaut `JSY-MK-194G`) reste inchangé et configurable. Jusqu'à 51 topics retained, contre 38 en V1.4.0. Les clés internes du pilote JSY, les réglages Web, les GPIO et les données de restauration ne changent pas.

```text
JSY-MK-194G/
  system/
    status, version, git_blob, ip, mac, wifi_rssi
  electricity/
    status, frequency
    1/ voltage, current, power, power_factor, energy_pos, energy_neg, name
    2/ voltage, current, power, power_factor, energy_pos, energy_neg, name
  pulse/
    status
    1/ status, count, total, unit, revision, name, factor
    2/ (identique)
    3/ (identique)
    4/ (identique)
```

| Ancien suffixe | Nouveau suffixe |
|---|---|
| status | system/status |
| version | system/version |
| main_git_blob | system/git_blob |
| modbus/status | electricity/status |
| frequency | electricity/frequency |
| ch1_* et ch2_* | electricity/1/* et electricity/2/* |
| pulse/* | inchangé |

Les mesures gardent leurs unités, valeurs, seuils et règles de déduplication. Les trois topics index `count`, `revision`, `total` conservent le QoS 1, l'ordre de publication et le retained ; les autres restent en QoS 0 retained. Les noms et les facteurs sont lus dans les réglages Web ou locaux, même si la voie est masquée ; ils sont publiés à la connexion puis uniquement sur changement. Les métadonnées Wi-Fi sont lues à la connexion et lors du ping existant (RSSI en dBm, IP et MAC texte), uniquement si le pilote les fournit et si la valeur a changé. Pas de nouveau timer. Le Last Will devient `system/status`. La sonde de restauration utilise `system/version`.

### Migration depuis V1.4.0 et retour arrière

1. Relever les quatre index bruts et vérifier leurs retained count/revision. Conserver config.py, channels.json, meters.json, le marqueur et le journal. Ne pas changer le préfixe ni effacer la Flash. Arrêter les écoulements pendant le redémarrage.
2. Mettre à jour par OTA (ou transférer ensemble app.py et restore.py depuis V1.4.0). Autoriser le client -restore à lire system/version et les huit topics pulse existants. Autoriser les nouvelles branches au client principal.
3. Adapter les consommateurs avant remise en service. Home Assistant : disponibilité électrique = system/status ET electricity/status ; disponibilité d'un compteur = system/status ET pulse/N/status. Garder les identifiants des entités existantes et leurs unités pour préserver l'historique.
4. Contrôler les quatre index, la fréquence, les deux voies, la disponibilité et les métadonnées dans MQTT Explorer. Les anciens retained ne sont pas supprimés automatiquement (compatibilité du retour arrière). Ils peuvent afficher des données périmées, y compris un ancien status online ; ne plus les utiliser dès la migration.
5. Après validation, supprimer individuellement les 17 anciens retained (status, version, main_git_blob, modbus/status, frequency et les six ch1_* et six ch2_*). Publier un payload vide avec retain sur chacun. **Ne jamais effacer pulse/#, ni tout le préfixe.** En cas de retour V1.4.0, les anciens chemins seront republiés ; adapter de nouveau les consommateurs et ne pas utiliser les retained V1.5 devenus obsolètes.

Les sections historiques ci-dessous décrivent les chemins des versions concernées, pas ceux de V1.5.0.

Tests hors carte : `python3 tests/test_port.py`, `python3 tests/test_network.py`, `python3 tests/test_commission.py`, `python3 tests/test_restore.py`, `python3 tests/test_regression.py`, `python3 tests/test_stress.py` et les autres tests du dossier tests. Valider aussi sur matériel, notamment après coupure de courant et reconnexion.

## Installation

1. Installer le firmware [MicroPython ESP32_GENERIC](https://micropython.org/download/ESP32_GENERIC/) via USB-C. Sauvegarder au préalable les fichiers présents sur la carte.
2. Dans Thonny, sélectionner MicroPython ESP32 et installer une version de **umqtt.simple** acceptant `connect(timeout=5)` sur la carte via le gestionnaire de paquets. Vérifier en console avec `from umqtt.simple import MQTTClient`.
3. Dans une copie locale de `source/config.py`, renseigner le Wi-Fi 2,4 GHz et le serveur MQTT. Laisser MQTT_USER vide si le serveur accepte les connexions anonymes. Ne jamais publier les identifiants.
4. Vérifier `from esp32 import PCNT` (API MicroPython v1.27.0). Copier config.py, channels.py, meters.py, dashboard.py, index.html, index_store.py, restore.py, pulses.py, modbus_lib.py, boot.py, ota_boot.py, ota.py, app.py puis main.py à la racine de la carte. Redémarrer. La console USB reste accessible sur UART0.
5. Pour un essai en parallèle du Pico, modifier **MQTT_CLIENT_NAME et MQTT_TOPIC_BASE** sur l’ESP32 et utiliser un JSY distinct. Pour le remplacement, arrêter le Pico avant de reprendre ses paramètres.

## V1.4.0 · Mise à jour Wi-Fi depuis Maintenance

**Installation initiale USB obligatoire** depuis V1.3.0 : relever les index, arrêter les écoulements, conserver config.py et les données de sauvegarde. Télécharger ensemble les six fichiers suivants depuis la branche esp32-micropython : app.py, ota_boot.py, ota.py, dashboard.py, index.html, main.py. Les autres fichiers de la V1.3.0 sont compatibles. Depuis V1.2.6, ajouter meters.py (nouveau depuis V1.3.0) ; par prudence, télécharger et transférer l'ensemble des dix fichiers applicatifs et les deux fichiers du lanceur. Ne pas effacer la Flash. Le lanceur main.py et ota_boot.py sont stables et ne seront pas remplacés par OTA.

Depuis le répertoire source sur Windows :

```powershell
$base = "https://raw.githubusercontent.com/Neuvidor/pico-jsy2mqtt/esp32-micropython/source"
$files = @("app.py","ota_boot.py","ota.py","dashboard.py","index.html","main.py")
foreach ($f in $files) { Invoke-WebRequest "$base/$f" -OutFile $f -ErrorAction Stop }
py -m mpremote connect COM7 fs cp app.py ota_boot.py ota.py dashboard.py index.html main.py :/
```

Conserver la clé WEB_EDIT_KEY privée et non vide dans config.py. Si nécessaire, modifier uniquement ce fichier localement puis le transférer. Redémarrer avec le bouton EN une fois le transfert terminé. Vérifier la version, les quatre index et les états MQTT et Web.

### Utilisation

1. Ouvrir **Maintenance** dans la barre de navigation.
2. **Vérifier sur GitHub** : le navigateur lit le manifeste OTA de la branche. La version installée et la version disponible sont affichées.
3. Saisir la clé privée puis **Télécharger et vérifier** : les fichiers sont téléchargés par le navigateur en HTTPS depuis le commit immuable annoncé et transférés sur le LAN par blocs de 768 octets. La carte vérifie les tailles et les SHA-256. La progression suit les octets reçus. Le navigateur doit rester ouvert pendant le transfert.
4. **Installer et redémarrer** : arrêter le débit d'eau et vérifier les quatre index. La carte sauvegarde les fichiers actifs et confirme la sauvegarde des index ainsi que la session MQTT avant de redémarrer. Une réinstallation de la même version permet de tester l'OTA.
5. Après démarrage, la nouvelle version est validée lorsque Web, MQTT et les quatre index sont opérationnels. Le JSY peut rester absent. Le délai de validation est de 180 s lorsque la boucle de supervision peut s'exécuter. En cas d'exception ou de redémarrage avant validation, le lanceur restaure la version précédente. **Restaurer la version précédente** permet aussi un retour manuel après validation. **Redémarrer** utilise la même vérification des index.

### Garanties et limites

- Le paquet complet est vérifié avant de remplacer les fichiers actifs. Les répertoires .ota-new et .ota-old contiennent le paquet et sa sauvegarde. Un état persistant (.ota-state) permet de reprendre une installation interrompue, ou de restaurer les fichiers sauvegardés, avant import de l'application. Le mécanisme suppose le fonctionnement de LittleFS et son renommage atomique ; en cas de corruption du système de fichiers, l'accès USB reste nécessaire.
- config.py, boot.py, main.py, ota_boot.py, channels.json, meters.json, marqueur d'initialisation, bibliothèque MQTT et journal des index sont exclus de la liste des fichiers remplaçables. Un changement du protocole OTA ou du lanceur nécessite une intervention USB.
- Les PCNT restent actifs pendant la réception des blocs. Le téléchargement et les écritures peuvent ralentir les traitements réseau. Les impulsions pendant le reset et avant la réactivation des PCNT peuvent être perdues ; aucune garantie de zéro perte. La RTC n'est pas une mémoire non volatile ; en cas de coupure électrique, la récupération dépend de MQTT ou de la FRAM.
- Le retour arrière automatique couvre les exceptions et le délai contrôlé par la boucle ; un blocage complet de l'interpréteur ou du système peut nécessiter un appui sur EN. Au redémarrage suivant, une version en essai non confirmée est restaurée. Il n'y a pas de watchdog matériel dédié.
- HTTPS est terminé par le navigateur, pas par l'ESP32. Le transfert LAN et la clé sont en HTTP clair : utiliser uniquement un LAN de confiance, ne jamais exposer le port Web à Internet. Les empreintes SHA-256 contrôlent l'intégrité, mais ne constituent pas une signature cryptographique de l'éditeur. Un navigateur ou un client LAN possédant la clé est autorisé à fournir du code.
- Pas de mise à jour automatique sans action humaine. Cette OTA concerne uniquement les fichiers applicatifs MicroPython, pas le firmware .bin. Une seule sauvegarde antérieure est conservée ; démarrer la préparation d'une autre installation remplace cette sauvegarde.

### Publication d'une version

Incrémenter PROJECT_VERSION dans app.py. Après commit des sources, exécuter `python3 tools/build_ota_manifest.py HEAD` puis publier ota-manifest.json dans un commit distinct sur esp32-micropython. Le manifeste pointe vers le commit source précédent, jamais vers la branche mutable pour le contenu des fichiers. Pour vérifier le mécanisme hors carte : `python3 tests/test_ota.py`. Test OTA exécuté sous CPython sur copies dont les SHA Git correspondent au dépôt : transfert, contrôle SHA-256, rejet des fichiers protégés, dix interruptions après remplacement d'un fichier actif, corruption du paquet, annulation et retour arrière. Le flush physique os.sync a été simulé ; ces tests ne qualifient ni LittleFS, ni le matériel, ni le Wi-Fi. Sur carte, tester une réinstallation, la coupure pendant le transfert, le retour arrière et la conservation des index avant utilisation en production.

## V1.3.0 · Personnalisation des quatre compteurs

Depuis la V1.2.6, remplacer ensemble **meters.py** (nouveau), **dashboard.py**, **index.html** et **main.py**. Conserver config.py (Wi-Fi, MQTT, GPIO), channels.json, meters.json s'il existe, pcnt-commissioned.flag et le journal. Ne pas effacer la Flash. Le format du journal RTC/FRAM, les index bruts et les topics MQTT restent inchangés.

### Utilisation

Dans la page Web, toucher un compteur ou choisir **Réglages → Compteur 1 à 4**. Renseigner une clé ASCII privée et non vide dans WEB_EDIT_KEY de config.py, si elle n'a pas encore été définie, puis redémarrer une seule fois pour activer l'édition. La clé circule en HTTP clair : utiliser uniquement un LAN de confiance.

| Champ | Utilisation |
|---|---|
| Nom, icône, couleur | Personnalisation indépendante de chaque compteur |
| Coefficient par impulsion | Nombre décimal strictement positif, de 0,000000001 à 1 000 000 000, jusqu'à 9 décimales ; virgule ou point dans le formulaire |
| Unité | Texte libre, 12 caractères maximum (L, m³, kWh, imp…) |
| Afficher | Masque les valeurs à l'écran uniquement ; le comptage et MQTT restent actifs |

| Capteur | Coefficient | Unité |
|---|---:|---|
| GIOANOLA 1 L/impulsion | 1 | L |
| GIOANOLA 1 L/impulsion | 0,001 | m³ |
| Compteur 0,25 L/impulsion | 0,25 | L |
| Compteur 0,1 L/impulsion | 0,1 | L |
| Compteur 1 000 imp/kWh | 0,001 | kWh |

Le total est calculé exactement à partir du nombre brut d'impulsions et du coefficient décimal, sans flottants. Exemple : 1 250 impulsions × 0,001 = 1,250 m³. Le formulaire affiche un aperçu et demande confirmation avant un changement d'unité ou de coefficient. **Attention : tout l'index historique est recalculé**, ce qui peut créer une discontinuité dans Home Assistant. Adapter ses unités et statistiques si nécessaire. Les topics count et revision sont conservés ; total et unit sont republiés après l'enregistrement, dès la prochaine publication MQTT possible. Les publications ne sont pas atomiques.

Les paramètres sont enregistrés à chaud dans meters.json, avec une copie de secours meters.json.bak. Pas d'écriture Flash à chaque impulsion. Au premier démarrage sans ce fichier, les valeurs de PULSE_INPUTS servent de défaut ; le fichier Web devient prioritaire ensuite, y compris si le serveur Web est désactivé. Si les deux copies sont illisibles, les valeurs de config.py sont reprises : contrôler l'unité et le coefficient avant de poursuivre l'exploitation. Les GPIO, fronts, filtres PCNT et index bruts ne sont pas modifiables depuis l'interface. Les compteurs non restaurés ne publient toujours aucun cumul provisoire.

Tests : `python3 tests/test_meters.py` depuis la racine ; vérifier également sur carte la conservation des index après modification à chaud, redémarrage et reconnexion MQTT. La personnalisation ne requiert pas de FRAM.

## V1.2.6 · Redémarrages successifs et diagnostic

Depuis la V1.2.5, relever les quatre index, vérifier les messages retained et arrêter la boucle. Remplacer ensemble **index_store.py**, **restore.py**, **dashboard.py**, **index.html** et **main.py** puis redémarrer. Conserver config.py, channels.json et pcnt-commissioned.flag. La lecture de l’ancien format de 80 octets est automatique. Le nouveau journal utilise 270 octets. Vérifier la place réservée en FRAM avant migration. La V1.2.5 ne sait pas relire le nouveau format.

Chaque enregistrement contient les quatre bases, les impulsions en attente, les masques de validité et de synchronisation, un identifiant de reprise, une séquence et un CRC16. Une écriture est relue avant validation. Deux enregistrements successifs sont vérifiés avant de publier une reprise. Un redémarrage avant le retour de MQTT conserve les impulsions provisoires séparément. Exemple pour une copie locale de 1 250, une base MQTT de 1 251 et deux nouveaux fronts, la reprise donne 1 253.

Dans **Compteurs**, ouvrir **Diagnostic de restauration** pour voir la séquence ou un défaut du journal, l’état de chaque voie et ses impulsions en attente de rapprochement. Le diagnostic est aussi disponible dans le champ journal de /state. L’état vérifié indique la validation de la base, indépendamment de l’acquittement des publications.

Les valeurs MQTT anormalement longues sont vidées par blocs de 256 octets. Si la taille restante dépasse 65 536 octets ou si la lecture du contenu échoue après identification du topic, le lecteur ferme la session. Au contrôle suivant, il exclut temporairement le topic fautif, puis le retente après un contrôle réussi. Les autres voies peuvent ainsi reprendre. Un en-tête illisible ou une panne réseau peut encore différer toute la reprise.

### Tests reproductibles

Depuis la racine, exécuter `python3 tests/test_stress.py` sans optimisation Python. Le script utilise des mémoires, des compteurs et des échanges MQTT simulés. Il teste la migration, 100 000 fronts et 1 940 redémarrages, 4 320 scénarios d’inversion de bit, 182 interruptions d’écriture, 70 000 acquittements, six coupures MQTT, des messages invalides et le diagnostic HTTP. Les interruptions modélisent une écriture partielle dans un emplacement, avec les autres octets intacts. Le pilote RTC réécrit le bloc entier. Les tests ne garantissent pas la conservation physique de ce bloc pendant une coupure ni le débit maximal sur carte.

## V1.2.5 · Reprise des index par voie

Depuis la V1.2.4, remplacer **restore.py**, **index_store.py** et **main.py** ensemble avant de redémarrer. Conserver config.py, channels.json et pcnt-commissioned.flag. Autoriser la lecture de version, pulse/N/count et pulse/N/revision et la publication de tous les topics du projet pour N de 1 à 4.

Chaque voie utilise le plus grand cumul absolu valide disponible au démarrage (FRAM configurée, RTC, count et révision MQTT), puis ajoute les impulsions nouvelles. Une révision absente est compatible avec la V1.2.4. Une valeur MQTT mal formée bloque la voie concernée. Les deux copies locales sont écrites et relues avant validation de la reprise. En cas de corruption, des impulsions provisoires ambiguës peuvent être perdues pour éviter un double comptage. Un index erroné trop élevé ne peut pas être corrigé en abaissant simplement count.

Le message retained pulse/N/revision contient trois champs séparés par deux-points (numéro, count brut, identifiant hexadécimal de reprise). Le numéro est repris depuis MQTT et peut repartir à 1 si la révision disparaît. L’identifiant permet de tracer la reprise. La protection contre le rejeu repose sur les copies locales et le contrôle par voie. Les publications successives ne sont pas atomiques. Une reconnexion peut répéter un cumul. Un PUBACK confirme la réception MQTT sans garantir une sauvegarde sur disque.

## V1.2.4 · Première mise en service automatique

Depuis la V1.2.3, remplacer **restore.py**, **index_store.py** puis **main.py**. Conserver config.py, channels.json et le système de fichiers de la carte. Depuis la V1.2.2, mettre également à jour pulses.py et index.html. Ne pas partager le préfixe MQTT avec un autre appareil.

### Carte neuve et broker sans index

Aucune création manuelle de topics n’est nécessaire. Le client de lecture temporaire (identifiant MQTT_CLIENT_NAME suivi de `-restore`) doit pouvoir lire les quatre topics count, les quatre topics revision et la version retained. Le client principal doit pouvoir publier sous MQTT_TOPIC_BASE.

- Au démarrage, comparaison des bases locales et MQTT avant publication. Un index local absolu égal à zéro reste valide.
- Sans index local ni marqueur, la carte attend deux contrôles MQTT positifs espacés d’au moins 30 secondes dans la même session principale. Chaque contrôle exige les abonnements acceptés, la relecture de la version retained et une réponse au ping. Une erreur ou une reconnexion relance ce délai.
- Si aucun ancien index n’est détecté, le départ est fixé à zéro pour les quatre voies. Les impulsions enregistrées pendant l’attente sont ajoutées avant la première publication retained. Cette initialisation ne recopie pas les cadrans mécaniques. Pour commencer avec des index existants, les renseigner sur le broker avant le premier démarrage.
- La carte crée une seule fois `pcnt-commissioned.flag` en Flash dès qu’une base est établie ou qu’un ancien compteur est détecté. Sa présence bloque toute nouvelle initialisation automatique à zéro, même après changement de préfixe. Ne pas le supprimer lors des mises à jour.

**Limite MQTT 3.1.1** — Une autorisation d’abonnement ne garantit pas la livraison de chaque valeur. Des droits masquant silencieusement les quatre index, un préfixe erroné ou une restauration tardive du broker peuvent simuler une installation vierge sur une carte sans marqueur. Avant une migration depuis une ancienne version ou un effacement de la Flash, vérifier les quatre index et la persistance du broker. Un fichier `pcnt-commissioned.flag` même vide sur la carte interdit le départ automatique à zéro.

### Reprise après coupure

Les valeurs count doivent être retained et contenir un entier décimal non signé sur 64 bits. Chaque voie valide est restaurée une seule fois, même si les autres manquent. Le journal distingue les impulsions provisoires (P0), les quatre index absolus (P1) et les lots partiels (PA à PN). Les instantanés conservent les impulsions reçues pendant l’attente.

Si une voie reste sans base fiable ou reçoit une valeur invalide, les voies résolues publient normalement. Les voies en attente restent silencieuses et affichent « Attente MQTT ». Le statut commun `JSY-MK-194G/pulse/status` reste `offline` tant que les quatre bases ne sont pas établies. Home Assistant peut donc présenter tout le groupe comme indisponible. Le JSY reste exploitable. Nouvelle tentative toutes les 30 secondes environ ou à la reconnexion. La lecture peut brièvement retarder la boucle réseau.

Les impulsions pendant la coupure et celles non publiées avant perte de la RAM RTC ne peuvent pas être reconstituées par MQTT. Les dernières valeurs reçues dépendent de la persistance du broker.

### Récupération manuelle des seules voies manquantes

Avec MQTT Explorer par exemple, publier les index de départ en texte décimal avec **Retain** activé sur les topics manquants. Saisir les impulsions brutes au démarrage du comptage, sans inclure les impulsions déjà comptées depuis. Utiliser 0 uniquement pour une voie dont le départ est effectivement nul, y compris les entrées inutilisées. Ne pas écraser un index réel. Une fois la restauration terminée, ces messages ne permettent plus de modifier les index locaux.

- `JSY-MK-194G/pulse/1/count`
- `JSY-MK-194G/pulse/2/count`
- `JSY-MK-194G/pulse/3/count`
- `JSY-MK-194G/pulse/4/count`

Exemple pour la voie 3 : 1 250 impulsions sauvegardées et 2 nouvelles donnent count = 1 252. Avec 1 L par impulsion, total = 1 252 L. Avec 0,25 L par impulsion, total = 313,00 L. La restauration ignore total et unit.

## V1.2.2 · Publication MQTT sur changement

Depuis la V1.2.1, transférer main.py et dashboard.py. Dans la copie locale de config.py, conserver les identifiants, les réglages Web et les compteurs. Mettre READ_INTERVAL à 350 et reprendre MQTT_MIN_STEPS du modèle. Redémarrer sans couper le 5 V pour préserver la mémoire RTC.

Les topics revision, count et total sont publiés en QoS 1 avec contrôle du PUBACK. Les autres publications restent en QoS 0. Tous utilisent retain=True. Le broker garde la dernière valeur par topic, sans historique des variations intermédiaires. Le ping toutes les 30 s ne republie aucune mesure.

| Événement | Messages |
|---|---|
| Démarrage ou reconnexion MQTT | Version, empreinte, état des liaisons et toutes les mesures disponibles |
| Variation | Uniquement les valeurs qui ont changé depuis leur dernière publication |
| Impulsions entre deux lectures | Derniers revision, count et total cumulés, sans renvoi de unit si inchangée |
| Changement de réglage Web | Actualisation de la voie concernée. Désactivation : effacement des six valeurs retenues par messages vides |
| JSY absent au démarrage ou trois lectures manquées à la suite | modbus/status passe à offline. Les PCNT restent actifs |
| Retour du JSY | Toutes les mesures électriques actives puis modbus/status à online |
| Perte de la session ESP32 | Le broker publie le Last Will offline sur status dès détection de la déconnexion |

Pour les mesures électriques, configurer dans Home Assistant les deux disponibilités **JSY-MK-194G/status** et **JSY-MK-194G/modbus/status** en mode `all`. Pour les compteurs, utiliser **JSY-MK-194G/status** et **JSY-MK-194G/pulse/N/status** (N de 1 à 4) en mode `all`. Adapter le préfixe à MQTT_TOPIC_BASE. Les valeurs sont `online` et `offline`. Le broker peut encore présenter un état Modbus ancien si l’ESP32 est déconnecté. Aucune configuration Home Assistant n’est créée automatiquement.

MQTT_MIN_STEPS exprime les seuils en multiples de la résolution du pilote (0,1 V, 0,01 A, 1 W, 0,01 Hz, 0,01 de facteur de puissance, 0,001 kWh). Exemple : voltage à 3 exige un écart de 0,3 V depuis la dernière valeur publiée. Par défaut, toute variation visible est transmise. Les passages par zéro et les changements de signe de puissance restent prioritaires.

## V1.2.1 · Affichage adaptatif et identification MQTT

Lors de la mise à jour depuis la V1.2, transférer ensemble main.py, dashboard.py et index.html à la racine de la carte. Conserver les réglages locaux et channels.json, en appliquant les paramètres V1.2.2 ci-dessus. Redémarrer puis actualiser le navigateur.

| Largeur CSS | Navigation | Compteurs | Réglages des voies |
|---|---|---|---|
| < 600 px | Bas | Liste | Plein écran |
| 600 à 1 023 px | Bas | 2 × 2 | Fenêtre |
| 1 024 à 1 439 px | Latérale | 4 colonnes | Fenêtre |
| ≥ 1 440 px | Latérale élargie | 4 colonnes | Fenêtre |

La navigation pointe vers les mesures, les compteurs, le diagnostic de connexion et le choix de la voie à éditer. La largeur de la fenêtre détermine la disposition, y compris après rotation. Les graphiques restent calculés par le navigateur.

À chaque connexion MQTT, deux messages sont envoyés avec retain=True sous MQTT_TOPIC_BASE, même sans JSY connecté.

| Topic par défaut | Contenu |
|---|---|
| JSY-MK-194G/version | 1.4.0, défini par PROJECT_VERSION dans app.py et affiché sur la page |
| JSY-MK-194G/main_git_blob | 12 premiers caractères du SHA-1 Git de app.py calculé au démarrage (nom de topic historique) ou indisponible |

Comparer le second message au début de la sortie de `git hash-object source/app.py`. Depuis V1.4.0, il identifie uniquement app.py, y compris les fins de ligne. Il ne couvre ni les autres fichiers ni les réglages. Incrémenter PROJECT_VERSION dans app.py et régénérer le manifeste OTA pour chaque nouvelle livraison. Le broker peut conserver ces valeurs quand la carte est hors ligne. Vérifier la connexion séparément.

## V1.2 · Tableau de bord et personnalisation des voies JSY

1. Sur la carte, conserver les paramètres Wi-Fi, MQTT et PCNT de la version précédente. Ajouter `WEB_PORT = 80` et `WEB_EDIT_KEY = ""` dans config.py. Pour modifier les voies, remplacer la chaîne vide par une clé ASCII privée et unique. Ne pas publier cette clé.
2. Redémarrer puis ouvrir `http://IP_DE_L_ESP32/` sur le réseau local. Utiliser uniquement sur un réseau de confiance. La consultation est libre et le trafic HTTP, clé comprise, circule en clair. Aucun accès Internet requis. WEB_PORT à 0 désactive le service Web sans annuler les réglages enregistrés.
3. Toucher une voie, choisir son nom et ses deux libellés de sens (32 caractères chacun), son icône et sa couleur. Saisir la clé et enregistrer. L’écriture flash a lieu uniquement si les paramètres changent. Une copie de secours est conservée. L’enregistrement remplace les réglages des deux voies, éviter les éditions simultanées.
4. Vérifier la réouverture après redémarrage. Le navigateur trace les 60 dernières secondes de puissance pendant la consultation. La fréquence et les quatre compteurs sont communs. Les onglets de diagnostic avancé et de réglages réseau ne sont pas inclus dans cette version.

Les noms ne changent pas les topics ch1_* et ch2_*. Désactiver une voie suspend ses six publications et masque ses valeurs sans arrêter le JSY. Les dernières valeurs reçues peuvent rester visibles dans Home Assistant. Réactiver une voie relance la publication. Inverser le sens change le signe de power et permute energy_pos et energy_neg, sans modifier les registres du JSY. Cela peut créer une discontinuité dans les statistiques. Choisir le sens avant la mise en service.

Le serveur HTTP est servi par la boucle principale. Les reconnexions MQTT peuvent ralentir la page, et une requête lente peut retarder la lecture série. Les compteurs matériels restent actifs. Vérifier le temps de réponse et la mémoire libre sur carte. Tests hors carte complémentaires avec `python3 tests/test_channels.py`.

## Quatre compteurs génériques

Sur ESP32-WROOM-32D, 4 unités PCNT sur 8 sont utilisées. Les deux canaux d’une unité partagent son index. Les unités 4 à 7 restent libres. [Espressif](https://docs.espressif.com/projects/esp-idf/en/v4.4/esp32/api-reference/peripherals/pcnt.html) · [MicroPython](https://docs.micropython.org/en/v1.27.0/library/esp32.html#esp32.PCNT)

| Voie MQTT | PCNT | GPIO |
|---|---|---|
| 1 | 0 | 25 |
| 2 | 1 | 26 |
| 3 | 2 | 27 |
| 4 | 3 | 32 |

Dans PULSE_INPUTS, chaque ligne définit GPIO, front (falling ou rising), filtre (1 à 1023 cycles de 80 MHz), poids par impulsion en chaîne décimale et unité. Par défaut, une impulsion vaut 1 imp. Exemple pour un capteur spécifié à 0,25 L par impulsion : `(25, "falling", 1023, "0.25", "L")`. Confirmer le poids réel sur chaque compteur.

Entrée avec rappel interne au 3,3 V. Contact sec isolé entre GPIO et GND, fermeture comptée par défaut. Pour une sortie active, vérifier la compatibilité logique 3,3 V et la référence commune. Ne jamais injecter 5 V ou 24 V. Le filtre maximal (~12,8 µs) ne supprime pas les rebonds mécaniques de plusieurs millisecondes. Prévoir un conditionnement externe si nécessaire.

Sous `JSY-MK-194G/pulse/1/` à `pulse/4/`, cinq topics par voie dont `revision`, `status`, `count` (impulsions), `total` (count × poids), `unit` (unité). Publication après validation des index au premier relevé connecté, après reconnexion puis sur variation, même sans JSY.

Le comptage démarre avant le Wi-Fi. IRQ de prolongement tous les 32 767 fronts. Pour des signaux rapides, vérifier que deux débordements ne surviennent pas avant le traitement de l’IRQ. Aucun débit maximal validé sur carte.

### Restauration des quatre index

Par défaut, `INDEX_STORAGE = "rtc"` réserve la mémoire utilisateur de `machine.RTC()` à ce projet. Aucun accès I²C ni écriture flash pour les index. Chaque front sélectionné déclenche une relecture des PCNT. Si le cumul a changé, les quatre nombres d’impulsions sont sauvegardés ensemble. Un timer de 250 ms rattrape une notification manquée ou prématurée, même hors connexion. Les callbacks MicroPython peuvent être retardés ou regroupés. Un reset avant la sauvegarde peut perdre les dernières impulsions. Pendant le démarrage, avant activation des PCNT, les fronts sont perdus.

Les index bruts restent associés aux positions 1 à 4. Conserver leur ordre. Le poids est réappliqué à tout l’index. Pour 1 L par impulsion, utiliser `"1", "L"` sur la voie concernée. Pour 0,25 L par impulsion, utiliser `"0.25", "L"` : les fractions de litre sont aussi sauvegardées.

Au démarrage, avant le Wi-Fi, lecture du dernier enregistrement valide (trois emplacements de 90 octets, numéro de séquence et CRC16). Si le plus récent est corrompu, comparaison du précédent avec MQTT avant publication. En l’absence de copie valide, appliquer la procédure V1.2.5 ci-dessus. Réserver toute la zone utilisateur RTC à ce projet.

La [mémoire RTC](https://docs.micropython.org/en/v1.27.0/library/machine.RTC.html#machine.RTC.memory) conserve les données après redémarrage logiciel. Ne pas compter sur elle après perte d’alimentation, sous-tension ou reset matériel. Pour tester, noter les quatre index, attendre la sauvegarde puis lancer `import machine; machine.soft_reset()` depuis la console série normale. Vérifier les valeurs restaurées puis envoyer une impulsion supplémentaire.

### Option future FRAM

Le pilote MB85RC256V utilise I²C0 (SDA 21, SCL 22, adresse configurable 0x50, octets 0 à 269 réservés). Ne sélectionner `"fram"` qu’après installation et vérification du module. Une FRAM vierge reprend les données RTC disponibles au démarrage. Il n’y a pas de synchronisation continue entre supports. Si la FRAM est inaccessible au démarrage, la carte revient sur RTC. Vérifier les index avant tout changement de support ou retour de la FRAM. Relever les index avant de couper le courant pour installer la FRAM. Pour initialiser une FRAM vierge, arrêter la boucle puis utiliser en console :

```python
from index_store import Journal, storage
from config import FRAM_ADDRESS
j = Journal(storage("fram", FRAM_ADDRESS))
print(j.saved)
# Seulement sur FRAM vierge, remplacer les quatre exemples par les index bruts relevés.
# j.save((123, 456, 789, 0))
```

Vérifier par relecture avant de changer INDEX_STORAGE. Le pilote FRAM a été testé en simulation uniquement.

### Recette sur carte

Sur chaque voie, injecter 100 impulsions propres en logique 3,3 V, vérifier +100 uniquement sur la voie testée. Refaire hors connexion puis rétablir MQTT et comparer les index. Contrôler aussi le passage de 32 767 à 32 768 avec un générateur. Vérifier les contacts réels séparément.

## Liaison JSY-MK-194G

| ESP32 | Interface TTL JSY |
|---|---|
| GPIO17 TX2 | RX |
| GPIO16 RX2 | TX |
| GND | GND logique isolé |

Utiliser uniquement des signaux 3,3 V côté ESP32. Vérifier l’alimentation et l’isolation galvanique de l’interface vis-à-vis du secteur avant tout raccordement USB. Ne pas relier deux maîtres au même UART.

## Vérification

- D2 est supposée active à l’état haut sur GPIO2. Vérifier LED_PIN sur l’exemplaire HW-394.
- Au démarrage, vérifier le Wi-Fi, MQTT puis la détection Modbus (adresses 1 à 10, neuf débits). Activer DEBUG pour lire l’adresse et le débit.
- S’abonner à `JSY-MK-194G/#` avant le démarrage. Attendre 13 mesures JSY et 12 valeurs PCNT après restauration puis uniquement les variations.
- Pour chaque préfixe `ch1_` et `ch2_`, vérifier voltage, current, power (signée), energy_pos, energy_neg et power_factor. La fréquence utilise le topic commun frequency.
- Comparer les deux puissances et les index avec les relevés du Pico. READ_INTERVAL est la période cible en ms entre débuts de lecture en ligne. Les délais réseau, Web ou série peuvent la dépasser.
## Modbus RTU · JSY-MK-194G

Une seule carte JSY sur la liaison. Détection par lecture seule des 14 registres à partir de 0x0048 ([manuel §4.4.1](https://mathieu.carbou.me/MycilaJSY/JSY-MK-194G.pdf)). La première réponse valide fournit les mesures. Pas de contrôle du modèle si un autre appareil utilise le même format.

- Essais indépendants des publications MQTT, priorité au réglage mémorisé ou à 4 800 bauds ID 1. Le délai de réponse inclut 150 ms de marge et la transmission de 69 octets en 8N1.
- Purge avant émission, assemblage des fragments, contrôle de l’adresse, de la fonction 03, de la longueur et du CRC16. Une erreur ne produit aucune mesure. Les anciennes valeurs peuvent rester affichées dans Home Assistant.
- Après 30 secondes sans réponse sur la voie sélectionnée, reprise automatique de la recherche. DEBUG affiche les diagnostics.
- Sur banc, simuler une interruption de la liaison série en conditions sûres et vérifier la reprise sans redémarrage. Comparer les relevés des deux voies à ceux du Pico.

## Supervision Wi-Fi et MQTT

Adaptation de [la passerelle Aldes](https://github.com/Neuvidor/Open-connect-box/blob/6205012a3b093ccdb9417776ef3fbc7bea4e4a3e/Software/Raspberry%20Pico%20W/uAldes/main.py). Réglages dans config.py.

- Au démarrage et après une perte Wi-Fi, laisser 10 s à la station pour se connecter, puis renouveler les tentatives en conservant les compteurs actifs.
- En cas d’erreur réseau, fermer la socket et ouvrir une nouvelle session. Après cinq échecs MQTT consécutifs, reprendre un cycle de tentatives sans redémarrage. Pause de 10 s entre les échecs, hors temps de connexion et de traitement.
- Délai de socket de 5 s, hors résolution DNS. Keepalive de 60 s et vérification de PINGRESP toutes les 30 s. La lecture directe de PINGRESP suppose un client uniquement éditeur en QoS 0 sans abonnement.
- Après reconnexion, publier le premier relevé complet puis les changements. Les PCNT continuent de compter pendant les tentatives. Le JSY est interrogé entre les essais MQTT si le serveur Web est actif. Seuls les cumuls sont récupérés, sans historique intermédiaire.

### Essais

Depuis la racine, lancer `python3 tests/test_stress.py`, `python3 tests/test_regression.py`, `python3 tests/test_modbus.py`, `python3 tests/test_port.py`, `python3 tests/test_network.py`, `python3 tests/test_pulses.py`, `python3 tests/test_index_store.py`, `python3 tests/test_restore.py` et `python3 tests/test_commission.py`. Ces simulations utilisent des doublures du matériel et du réseau. Sur carte, couper puis rétablir séparément le point d’accès et le broker de test. Vérifier la reprise des 25 topics de mesure et des deux topics de version, des trois disponibilités et la stabilité au repos pendant plusieurs cycles de ping.

## Comportement de la LED

| Phase              | État de la LED                   |
|--------------------|----------------------------------|
| Boot               | Allumée 2 s, puis éteinte        |
| Connexion Wi-Fi ou MQTT | Éteinte pendant les tentatives |
| Session MQTT active | Allumée |
| Lot de mesures publié | Extinction de 50 ms par Timer 1, sans attente dans la boucle |

## 📄 Licence

Projet open-source sous licence MIT.

## 👤 Auteur

Neuvidor
