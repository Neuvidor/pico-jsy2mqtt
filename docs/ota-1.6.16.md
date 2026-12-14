# JSY V1.6.16 · protocole OTA 2

## Migration depuis la V1.6.14 ou 1.6.15

Installer **par USB** sur ESP32 classique sous MicroPython 1.27.0, déjà configuré. Fermer tout autre terminal sur COM7. Attendre la sauvegarde des index et arrêter les écoulements avant de couper l'acquisition. Vérifier la configuration et les index avant et après intervention. Ne pas formater la Flash.

Extraire dist/JSY-1.6.16-USB.zip et exécuter dans le dossier extrait.

```powershell
py -m mpremote connect COM7 fs cp app.py channels.py dashboard.py index.html index_store.py meters.py modbus_lib.py ota.py pulses.py restore.py :/ + fs cp -r mpy1616 :/ + fs cp ota_boot.py main.py :/ + reset + repl
```

Conserver boot.py, config.py, les réglages, RTC et NVS. Ce chargeur ignore les dossiers de réception et l'état du protocole 1. Ils ne sont pas effacés automatiquement. Si le transfert USB échoue, corriger la cause et le terminer avant de redémarrer. Il ne bénéficie pas du retour arrière OTA.

Vérifier BOOT import app mpy sur la console puis /state (version 1.6.16, ota.protocol 2, ota.trial false), MQTT, les mesures et l'index. Recharger la page Web.

## Prochaines mises à jour

L'ancienne interface consulte ota-manifest.json (protocole 1). La nouvelle consulte ota-v2.json (protocole 2). Les deux manifestes sont indépendants. La première installation du protocole 2 impose le remplacement USB du lanceur.

Le navigateur lit les fichiers du commit indiqué dans le manifeste. Utiliser uniquement sur un réseau de confiance. La connexion locale à l'ESP32 est en HTTP et la clé administrateur y circule en clair. SHA-256 contrôle l'intégrité par rapport au manifeste transmis. Il n'y a pas de signature cryptographique de l'éditeur.

Le lot comporte neuf modules .mpy, la page HTML compressée et sa version brute pour les clients sans gzip. Taille totale maximale de 256 Kio. Avant transfert, le gestionnaire vérifie l'espace pour les données manquantes avec 64 Kio de marge. Ce contrôle ne garantit pas la réussite de chaque écriture.

- Garder le navigateur ouvert au premier plan et les écoulements arrêtés. Un arrêt du microcontrôleur rend le comptage indisponible pendant le redémarrage.
- Les blocs de 768 octets sont réessayés jusqu'à trois fois après un problème réseau. Un acquittement perdu ne duplique pas le dernier bloc.
- Après 120 secondes sans activité, la session de transfert expire. Les fichiers restent disponibles. Après fermeture ou redémarrage, se reconnecter et relancer la même mise à jour. Les fichiers terminés sont contrôlés, un fichier partiel aligné reprend au bloc suivant, un fichier tronqué en cours de bloc est repris depuis le début. Une erreur SHA-256 impose de relancer. Un nouveau lot remplace la réception précédente.
- Les dossiers .ota16-a et .ota16-b alternent. Le précédent lot est conservé jusqu'à la préparation suivante. La base USB est séparée. Le journal des index, la configuration, les réglages, le lanceur et MicroPython lui-même sont hors lot.
- La progression réserve 90 % au transfert, puis 92 % au contrôle, 95 % à l'installation et 98 % à l'essai. Seule la nouvelle version avec essai terminé autorise 100 %. Si la réponse d'installation est perdue, le navigateur consulte /state sans réémettre aveuglément l'ordre.
- Le chargeur écrit l'état d'essai avant d'importer le lot. Il contrôle les empreintes et la version. L'application valide après le cycle MQTT avec les bases requises pour les voies actives. Sans validation, le prochain redémarrage restaure la version précédente. Le délai de 180 secondes dépend de la progression de la boucle. Un blocage précoce peut demander un redémarrage manuel.
- Les cinq derniers événements OTA sont visibles dans Maintenance, /state et /diagnostics. Un défaut d'écriture du journal ou une coupure brutale peut empêcher d'enregistrer la cause exacte. Si un lot validé est illisible au démarrage, le chargeur revient à la base USB.

## Tests hors carte

Depuis la racine, utiliser mpy-cross 1.27.0 et Chromium avec Playwright Python. Exécuter chaque script dans un processus distinct.

```bash
python tools/build_mpy1616.py
python tests/test_ota.py
python tests/browser1616.py
python tests/refresh1614.py
python tests/settings1615.py
```

Le test OTA utilise les fichiers réels et simule un gestionnaire de protocole 2 dont la version est inférieure. Aucun appareil en V1.6.15 d'origine ne sait recevoir ce lot. Les 140 positions de blocs sont exercées avec reprise et doublon. Le test couvre aussi écriture déchirée, place insuffisante, expiration, interruption MQTT, défaut de journal, contrôles SHA, coupures avant et après renommage des trois états, exception mémoire simulée, délai d'essai et retour entre deux dossiers. Le test Chromium perd les réponses de début, bloc, fin et installation. Les tests simulent les resets, la Flash et le réseau. Ils ne valident pas la mémoire réelle, LittleFS sous coupure électrique, le Wi-Fi ou l'exécution du bytecode sur la carte.

## Publication

Le script tools/manifest1616.py prend le SHA complet du commit contenant les sources et dist/ota-1.6.16. Vérifier toutes les empreintes puis publier ota-v2.json dans un second commit. Garder les anciennes versions de dossiers référencées. Adapter les versions et les tests à chaque livraison.
