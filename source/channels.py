"""Paramètres des voies, indépendants du nom des topics."""
import json
import os

PATH = "channels.json"


def defaults():
    return [dict(name="Voie %d" % (i+1), enabled=True, invert=False,
                 positive="Import", negative="Export", icon="⚡", color=color)
            for i, color in enumerate(("#32e4be", "#59baff"))]


def validate(rows):
    if type(rows) is not list or len(rows) != 2:
        raise ValueError()
    for row in rows:
        if type(row) is not dict or len(row) != 7:
            raise ValueError()
        for key in ("name", "positive", "negative", "icon", "color"):
            s = row.get(key)
            if type(s) is not str or not s.strip() or len(s) > 32 or any(ord(c)<32 for c in s):
                raise ValueError()
            row[key] = s.strip()
        color = row["color"]
        if len(color)!=7 or color[0]!="#" or any(c not in "0123456789abcdef" for c in color[1:].lower()):
            raise ValueError()
        if row["icon"] not in ("⚡", "☀", "⌂", "♨", "◉", "↯"):
            raise ValueError()
        if type(row.get("enabled")) is not bool or type(row.get("invert")) is not bool:
            raise ValueError()
    return rows


def load():
    for path in (PATH, PATH+".bak"):
        try:
            with open(path) as stream:
                return validate(json.load(stream))
        except (OSError, ValueError):
            pass
    return defaults()


def save(rows):
    validate(rows)
    with open(PATH+".tmp", "w") as stream:
        stream.write(json.dumps(rows))
    try:
        with open(PATH) as stream:
            validate(json.load(stream))
    except (OSError, ValueError):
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
        elif row["invert"] and prefix+"power" in raw:
            data[prefix+"power"] = -raw[prefix+"power"]
            pos, neg = prefix+"energy_pos", prefix+"energy_neg"
            data[pos], data[neg] = raw[neg], raw[pos]
    return data
