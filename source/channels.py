"""Paramètres des voies électriques, migration sans écraser V1.5."""
import json
import os

PATH = "channels-v16.json"
LEGACY_PATH = "channels.json"
KEYS = ("name", "enabled", "invert", "allow_negative", "icon", "color")
ICONS = ("⚡", "☀", "⌂", "♨", "◉", "↯")


def defaults():
    return [dict(name="Voie %d" % (i+1), enabled=True, invert=False,
                 allow_negative=True, icon="⚡", color=color)
            for i, color in enumerate(("#32e4be", "#59baff"))]


def validate(rows):
    if type(rows) is not list or len(rows) != 2:
        raise ValueError("Deux voies requises")
    result = []
    for row in rows:
        if type(row) is not dict or set(row) != set(KEYS):
            raise ValueError("Champs invalides")
        row = row.copy()
        for key in ("name", "icon", "color"):
            s = row[key]
            if type(s) is not str or not s.strip() or len(s) > 32 or any(ord(c)<32 or ord(c)==127 for c in s):
                raise ValueError("Champ invalide")
            row[key] = s.strip()
        color = row["color"]
        if len(color)!=7 or color[0]!="#" or any(c not in "0123456789abcdef" for c in color[1:].lower()):
            raise ValueError("Couleur invalide")
        if row["icon"] not in ICONS or any(type(row[k]) is not bool for k in ("enabled","invert","allow_negative")):
            raise ValueError("Option invalide")
        result.append(row)
    return result


def read(path):
    with open(path) as stream:
        return validate(json.load(stream))


def load():
    for path in (PATH, PATH+".bak"):
        try:
            return read(path)
        except (OSError, ValueError, TypeError):
            pass
    for path in (LEGACY_PATH, LEGACY_PATH+".bak"):
        try:
            with open(path) as stream:
                old = json.load(stream)
            rows = [{k: (True if k=="allow_negative" else row[k]) for k in KEYS} for row in old]
            return validate(rows)
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return defaults()


def save(rows):
    rows = validate(rows)
    with open(PATH+".tmp", "w") as stream:
        stream.write(json.dumps(rows))
    if read(PATH+".tmp") != rows:
        raise OSError("Vérification des réglages impossible")
    try:
        read(PATH)
    except (OSError, ValueError, TypeError):
        pass
    else:
        if PATH+".bak" in os.listdir():
            os.remove(PATH+".bak")
        os.rename(PATH, PATH+".bak")
    if PATH in os.listdir():
        os.remove(PATH)
    os.rename(PATH+".tmp", PATH)


def apply(raw, rows):
    data = raw.copy()
    for i, row in enumerate(rows):
        prefix = "ch%d_" % (i+1)
        if not row["enabled"]:
            for key in raw:
                if key.startswith(prefix):
                    del data[key]
        elif prefix+"power" in raw:
            if row["invert"]:
                data[prefix+"power"] = -raw[prefix+"power"]
                pos, neg = prefix+"energy_pos", prefix+"energy_neg"
                if pos in raw and neg in raw:
                    data[pos], data[neg] = raw[neg], raw[pos]
            if not row.get("allow_negative", True) and data[prefix+"power"] < 0:
                data[prefix+"power"] = 0
    return data
