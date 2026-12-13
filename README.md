# pico-jsy2mqtt · ESP32 MicroPython V1.1 · supervision réseau et Modbus

Portage pour HW-394 USB-C avec ESP32-WROOM-32D. La version Pico reste sur [main](https://github.com/Neuvidor/pico-jsy2mqtt/tree/main).

## Installation

1. Installer le firmware [MicroPython ESP32_GENERIC](https://micropython.org/download/ESP32_GENERIC/) via USB-C. Sauvegarder au préalable les fichiers présents sur la carte.
2. Dans Thonny, sélectionner MicroPython ESP32 et installer une version de **umqtt.simple** acceptant `connect(timeout=5)` sur la carte via le gestionnaire de paquets. Vérifier en console avec `from umqtt.simple import MQTTClient`.
3. Dans une copie locale de `source/config.py`, renseigner le Wi-Fi 2,4 GHz et le serveur MQTT. Laisser MQTT_USER vide si le serveur accepte les connexions anonymes. Ne jamais publier les identifiants.
4. Copier config.py, modbus_lib.py, boot.py puis main.py à la racine de la carte. Redémarrer. La console USB reste accessible sur UART0.
5. Pour un essai en parallèle du Pico, modifier **MQTT_CLIENT_NAME et MQTT_TOPIC_BASE** sur l’ESP32 et utiliser un JSY distinct. Pour le remplacement, arrêter le Pico avant de reprendre ses paramètres.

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
- S’abonner à `JSY-MK-194G/#` avant le démarrage. Attendre 13 valeurs initiales puis uniquement les variations.
- Pour chaque préfixe `ch1_` et `ch2_`, vérifier voltage, current, power (signée), energy_pos, energy_neg et power_factor. La fréquence utilise le topic commun frequency.
- Comparer les deux puissances et les index avec les relevés du Pico. READ_INTERVAL est une pause en millisecondes après chaque cycle.
## Modbus RTU · JSY-MK-194G

Une seule carte JSY sur la liaison. Détection par lecture seule des 14 registres à partir de 0x0048 ([manuel §4.4.1](https://mathieu.carbou.me/MycilaJSY/JSY-MK-194G.pdf)). La première réponse valide fournit les mesures. Pas de contrôle du modèle si un autre appareil utilise le même format.

- Un essai par cycle MQTT actif, en commençant à 9600 bauds. Le délai de réponse inclut 100 ms de marge et la transmission de 69 octets en 8N1.
- Purge avant émission, assemblage des fragments, contrôle de l’adresse, de la fonction 03, de la longueur et du CRC16. Une erreur ne produit aucune mesure. Les anciennes valeurs peuvent rester affichées dans Home Assistant.
- Après trois lectures consécutives sans trame valide, reprise automatique de la recherche. Une erreur UART déclenche directement la redétection. DEBUG affiche les diagnostics.
- Sur banc, simuler une interruption de la liaison série en conditions sûres et vérifier la reprise sans redémarrage. Comparer les relevés des deux voies à ceux du Pico.

## Supervision Wi-Fi et MQTT

Adaptation de [la passerelle Aldes](https://github.com/Neuvidor/Open-connect-box/blob/6205012a3b093ccdb9417776ef3fbc7bea4e4a3e/Software/Raspberry%20Pico%20W/uAldes/main.py). Réglages dans config.py.

- Au démarrage et après une perte Wi-Fi, laisser 10 s à la station pour se connecter, puis redémarrer si elle reste hors ligne.
- En cas d’erreur réseau, fermer la socket et ouvrir une nouvelle session. Après cinq échecs MQTT consécutifs, redémarrer. Pause de 10 s entre les échecs, en plus de la séquence LED et du temps de connexion.
- Délai de socket de 5 s, hors résolution DNS. Keepalive de 60 s et vérification de PINGRESP toutes les 30 s. La lecture directe de PINGRESP suppose un client uniquement éditeur en QoS 0 sans abonnement.
- Après reconnexion, publier le premier relevé complet puis les changements. Pendant les tentatives, les acquisitions sont suspendues. Aucun historique local ni rattrapage des mesures intermédiaires. Une panne durable peut entraîner des redémarrages répétés.

### Essais

Depuis la racine, lancer `python3 tests/test_modbus.py`, `python3 tests/test_port.py` puis `python3 tests/test_network.py`. Ces simulations utilisent des doublures du matériel et du réseau. Sur carte, couper puis rétablir séparément le point d’accès et le broker de test. Vérifier la reprise des 13 topics et la stabilité au repos pendant plusieurs cycles de ping.

## Comportement de la LED

| Phase              | État de la LED                   |
|--------------------|----------------------------------|
| Boot               | Allumée 2 s, puis éteinte        |
| Connexion WiFi     | Clignotement lent 1 Hz           |
| Connexion MQTT     | Clignotement lent 1 Hz           |
| Connexion réussie  | 3 clignotements rapides + fixe 1 s + OFF |
| Fonctionnement     | Allumée fixe                     |
| Publication MQTT   | Extinction 50 ms puis allumée    |


## 📄 Licence

Projet open-source sous licence MIT.

## 👤 Auteur

Neuvidor
