# Audit des interactions sur ESP32 · V1.6.12

Base étudiée [V1.6.11](https://github.com/Neuvidor/pico-jsy2mqtt/tree/f86fa394949d0081110ae124502f0267b35b59ec). Le journal USB comporte une perte de session 110 après le premier relevé de 33 s, des erreurs de connexion 110 et -203, puis une relance radio suivie de deux refus de reconfiguration. Le RSSI mesuré reste entre −35 et −26 dBm. Aucun de ces relevés n’identifie à lui seul la cause de la première perte.

## Rejeu et correctifs

| Scénario simulé | Avant | Après |
|---|---|---|
| Pilote déclarant IDLE à 0, 2 et 6 s | 3 appels de connexion | 1 tentative de 30 s, déconnexion puis pause de 2 s avant nouvel essai |
| Connexions MQTT échouant avec 110, -203, -203 | compteur à 0 | compteur à 3 |
| Écriture NVS de 230 ms avant le départ UART | délai JSY amputé de 230 ms, expiration au contrôle suivant à 90 ms | horodatage repris après écriture, aucun timeout à 90 ms |
| Acquittement déjà disponible après 850 ms de travail local | délai de 750 ms vérifié avant lecture | contrôle de disponibilité avant de conclure à une expiration, sans nouvelle attente |
| Erreur de création de l’écoute HTTP | service Web indisponible jusqu’au redémarrage | fermeture de la socket et nouvel essai après 5 s |

1. Démarrage et compteurs. Le boot standard ne dort plus deux secondes. Les quatre PCNT démarrent avant la lecture du journal. Les bases restaurées sont ajoutées aux compteurs démarrés. Le timer de rattrapage, les IRQ, la NVS et les formats d’index sont conservés. Une impulsion avant le démarrage du PCNT ou une coupure avant confirmation de la sauvegarde restent des risques.
2. Série. L’horloge est relue au retour du stockage. Le pilote JSY, la vitesse mémorisée, le CRC et le balayage restent inchangés. Une opération Flash synchrone peut encore retarder la lecture.
3. Wi-Fi. Le pilote reçoit reconnects=0 lorsque disponible. La boucle ne rappelle plus connect pendant la fenêtre d’association, même si le statut intermédiaire est ambigu. Le mécanisme de récupération garde ses limites de 45 s et trois échecs en l’absence de trafic HTTP, de 120 s sans association et de cinq minutes entre relances. Une panne isolée du broker peut encore provoquer une première relance. Le réarmement après relance exige un PINGRESP valide.
4. MQTT. L’adresse IPv4 validée est fournie directement à connect. Le port ESP32 fait déjà une résolution interne. La seconde session de restauration conserve son rôle et désinscrit explicitement la socket du poller. La session principale conserve les topics, les révisions et le QoS des index. Les erreurs 110 et -203 alimentent la même série. Cette modification ne démontre pas une fuite de mémoire.
5. Web. La perte d’association ferme le client et l’écoute. L’écoute est recréée après reconnexion. La page utilise /live pour les mesures et /state reste complet. Dans la simulation avec quatre compteurs, 1 794 octets contre 2 586. Les tailles dépendent des données. La requête déjà assemblée est traitée sans être relue par blocs.
6. Mémoire. Le seuil GC de 8 Kio concerne les allocations cumulées, sans réserver de RAM au pilote. La série NET et /diagnostics exposent la somme libre et le plus grand bloc des tas IDF HEAP_DATA. Ces valeurs ne mesurent pas la disponibilité de chaque pool lwIP. Les minima sont échantillonnés. LOCAL expose les réponses JSY valides, expirations, requêtes et erreurs HTTP, séquence du journal et erreurs de persistance. Le numéro de séquence ne mesure pas des litres.

## Vérification reproductible

Depuis la racine avec CPython 3.12 et mpy-cross 1.27.0, exécuter chaque script dans un processus distinct.

```sh
python tools/build_mpy1612.py
for t in tests/test*.py; do python "$t" || exit 1; done
```

17 scripts exécutés sur ordinateur. Les tests interactions, service168, wifi1611, parallel1612 et web1610 ont aussi été exécutés sur le texte Python préparé pour la compilation. Le bytecode a été construit et ses sommes vérifiées, sans exécution physique sur l’ESP32.

- test_interactions.py rejoue les trois premiers scénarios, injecte 1 000 erreurs -203 après ouverture de socket, un échec de bind et un acquittement retardé par le stockage.
- test_parallel1612.py utilise des sockets TCP locales, un répondant MQTT minimal, une UART et quatre PCNT simulés. Pour 157 secondes simulées, 400 connexions MQTT dont 100 PING sans réponse, 400 requêtes Web, 20 pertes d’association simulées, 447 réponses JSY sans timeout et quatre index à 100. Quatre descripteurs ouverts avant et après sous Linux.
- test_service168.py et test_web1610.py couvrent notamment 1 000 PUBACK, 500 pages et les transferts partiels. Les tests du journal couvrent les erreurs de commit et la reprise.

## Validation physique

Installer par USB sur la carte déjà configurée. Comparer les index avant et après. Laisser la console ouverte avec la page affichée pendant au moins 10 min, puis poursuivre 24 h. Le compteur JSY doit croître si le module est raccordé. Contrôler l’absence de redémarrage spontané, les publications et les erreurs. Tester séparément la perte du broker et la perte d’association sur un réseau de test. Vérifier la reprise automatique et le nombre connu d’impulsions sur chaque voie utilisée. Conserver les lignes NET, LOCAL et MQTT fault autour de tout incident sans débrancher la carte.
