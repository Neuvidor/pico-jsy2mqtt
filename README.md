# pico-jsy2mqtt · ESP32 MicroPython V1.0

Portage pour HW-394 USB-C avec ESP32-WROOM-32D. La version Pico reste sur [main](https://github.com/Neuvidor/pico-jsy2mqtt/tree/main).

## Installation

1. Installer le firmware [MicroPython ESP32_GENERIC](https://micropython.org/download/ESP32_GENERIC/) via USB-C. Sauvegarder au préalable les fichiers présents sur la carte.
2. Dans Thonny, sélectionner MicroPython ESP32 et installer **umqtt.simple** sur la carte via le gestionnaire de paquets. Vérifier en console avec `from umqtt.simple import MQTTClient`.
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
- Au démarrage, vérifier le Wi-Fi, la détection Modbus (adresses 1 à 10, neuf débits), puis MQTT. Activer DEBUG pour lire l’adresse et le débit.
- S’abonner à `JSY-MK-194G/#` avant le démarrage. Attendre 13 valeurs initiales puis uniquement les variations.
- Pour chaque préfixe `ch1_` et `ch2_`, vérifier voltage, current, power (signée), energy_pos, energy_neg et power_factor. La fréquence utilise le topic commun frequency.
- Comparer les deux puissances et les index avec les relevés du Pico. READ_INTERVAL est une pause en millisecondes après chaque cycle.
- Comme sur Pico, si la connexion initiale ou la détection échoue, corriger la cause et redémarrer.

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
