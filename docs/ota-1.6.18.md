# JSY V1.6.18 · HTTP et OTA 2

Pour une carte sur base USB V1.6.16 dont le téléchargement V1.6.17 est en pause, utiliser l’archive USB V1.6.18 sous MicroPython 1.27. Fermer les onglets, arrêter les débits, vérifier les index et la sauvegarde, libérer COM7. Le comptage s’interrompt pendant la copie et le redémarrage. Ne pas formater la carte. Depuis le répertoire extrait, exécuter sous PowerShell

```powershell
py -m mpremote connect COM7 fs cp app.py channels.py dashboard.py index.html index_store.py meters.py modbus_lib.py ota.py pulses.py restore.py :/ + fs cp -r mpy1618 :/ + fs cp ota_boot.py main.py :/ + reset + repl
```

Cette procédure conserve config.py, boot.py, les réglages et la NVS. Elle ne modifie pas le pointeur d’un lot OTA déjà actif qui garderait la priorité au démarrage. Un transfert partiel dans le dossier inactif ne sélectionne pas ce lot. En cas d’échec de copie, terminer la copie avant redémarrage. Vérifier la version par /health puis les index par /live avant de rétablir les écoulements.

## Comportement

- Le serveur traite un client à la fois. Il lit jusqu’à six fragments disponibles par passage avec un budget de 8 ms. Une requête incomplète expire après 4 s sans progression, une réponse après 5 s sans progression. La limite globale reste de 20 s.
- /state et /diagnostics sont sérialisés par champs. Le navigateur interrompt sa lecture périodique au lancement et espace les blocs de 60 ms. Un accusé OTA illisible déclenche une nouvelle tentative. Le contrôle de doublon conserve une empreinte SHA-256 du bloc encodé.
- Pendant la réception et dans les trois secondes suivant une activité OTA, les GET /, /live, /state et /diagnostics peuvent recevoir HTTP 503 avec busy=ota. Réessayer après la pause. /health reste autorisé sur le même serveur. Une perte complète du réseau le rendra également inaccessible.
- /health expose la version, la phase, les octets reçus, la dernière opération, MQTT, la RAM libre et son minimum échantillonné à la fin des opérations OTA. fault contient la cause, la route, le type d’exception, les octets envoyés et la durée en ms du dernier incident de traitement. Le Wi-Fi, MQTT, le journal et l’acquisition continuent pendant les transferts.

## Vérifications logicielles

Exécuter les scripts tests/test*.py séparément à la racine. tests/test_http1618.py utilise les deux lots publiés, fragmente les requêtes et les réponses, coupe les requêtes, répète les blocs et force deux expirations à 20 038 et 20 806 octets. Il contrôle /health, une erreur mémoire injectée et les empreintes finales. tests/test_ota.py couvre les interruptions des 156 blocs et le retour arrière. tests/browser1616.py utilise Chromium avec la page V1.6.16 ou NEW_UI=1 avec celle de V1.6.18. Les tests simulent le matériel et ne reproduisent pas les contraintes physiques exactes de RAM, Flash ou radio.
