"""Personnalisation des compteurs, indépendante des index PCNT."""
import json
import os

PATH = "meters.json"
ICONS = ("💧", "⚡", "🔥", "◉", "⌂", "↯")
COLORS = ("#59baff", "#32e4be", "#c5a5ff", "#ffba75")
KEYS = ("name", "icon", "color", "enabled", "weight", "unit")


def defaults(settings=None):
    if settings is None:
        from config import PULSE_INPUTS
        settings = PULSE_INPUTS
    return [dict(name="Compteur %d" % (i+1), icon="💧", color=COLORS[i],
                 enabled=True, weight=row[3], unit=row[4])
            for i, row in enumerate(settings)]


def factor(weight):
    if type(weight) is not str or len(weight) > 20:
        raise ValueError("Coefficient invalide")
    parts = weight.split(".")
    if len(parts) > 2 or any(not p or any(c not in "0123456789" for c in p) for p in parts):
        raise ValueError("Coefficient décimal positif requis")
    d = len(parts[1]) if len(parts) == 2 else 0
    n = int("".join(parts))
    if d > 9 or not 0 <= n <= 1000000000 * 10**d:
        raise ValueError("Coefficient hors limites")
    return n, d


def validate_row(row):
    if type(row) is not dict or set(row) != set(KEYS):
        raise ValueError("Champs invalides")
    row = row.copy()
    for key, limit in (("name", 32), ("unit", 12)):
        s = row[key]
        if type(s) is not str or not s.strip() or len(s) > limit or any(ord(c) < 32 or ord(c) == 127 for c in s):
            raise ValueError("Nom ou unité invalide")
        row[key] = s.strip()
    if type(row["icon"]) is not str or row["icon"] not in ICONS:
        raise ValueError("Icône invalide")
    c = row["color"]
    if type(c) is not str or len(c) != 7 or c[0] != "#" or any(x not in "0123456789abcdef" for x in c[1:].lower()):
        raise ValueError("Couleur invalide")
    row["color"] = c.lower()
    if type(row["enabled"]) is not bool:
        raise ValueError("Activation invalide")
    n, d = factor(row["weight"])
    if not n and row["enabled"]:
        raise ValueError("Coefficient nul sur une voie active")
    # Normalisation sans flottants, en conservant la précision choisie.
    row["weight"] = decimal(n, d)
    return row


def validate(rows):
    if type(rows) is not list or len(rows) != 4:
        raise ValueError("Quatre compteurs requis")
    return [validate_row(row) for row in rows]


def decimal(n, d):
    s = str(n)
    if d:
        s = "0" * max(0, d + 1 - len(s)) + s
        s = s[:-d] + "." + s[-d:]
    return s


def read(path):
    with open(path) as stream:
        return validate(json.load(stream))


def load(fallback=True):
    for path in (PATH, PATH + ".bak"):
        try:
            return read(path)
        except (OSError, ValueError, TypeError):
            pass
    return defaults() if fallback else None


def save(rows):
    rows = validate(rows)
    with open(PATH + ".tmp", "w") as stream:
        stream.write(json.dumps(rows))
    if read(PATH + ".tmp") != rows:
        raise OSError("Vérification des réglages impossible")
    try:
        read(PATH)
    except (OSError, ValueError, TypeError):
        pass
    else:
        if PATH + ".bak" in os.listdir():
            os.remove(PATH + ".bak")
        os.rename(PATH, PATH + ".bak")
    if PATH in os.listdir():
        os.remove(PATH)
    os.rename(PATH + ".tmp", PATH)


def apply(data, rows):
    """Recalcul exact du total, sans modifier count, revision ni le journal."""
    out = data.copy()
    for i, row in enumerate(rows):
        prefix = "pulse/%d/" % (i + 1)
        if prefix + "count" not in data:
            continue
        n, d = factor(row["weight"])
        out[prefix + "total"] = decimal(data[prefix + "count"] * n, d)
        out[prefix + "unit"] = row["unit"]
    return out


def edit(rows, request):
    """Modification optimiste d'une seule voie, sans écraser un autre écran."""
    if type(request) is not dict or set(request) != {"index", "before", "row"}:
        raise ValueError("Requête invalide")
    i = request["index"]
    if type(i) is not int or not 0 <= i < 4:
        raise ValueError("Compteur invalide")
    if validate_row(request["before"]) != rows[i]:
        return None
    result = rows[:]
    result[i] = validate_row(request["row"])
    # Préserver les anciens coefficients hors plage lors des autres éditions.
    if result[i]["weight"] != rows[i]["weight"]:
        n, d = factor(request["row"]["weight"])
        if d > 3 or len(request["row"]["weight"].split(".")[0]) > 4:
            raise ValueError("Coefficient de 0.000 à 9999.999")
        result[i]["weight"] = decimal(n * 10**(3-d), 3)
    return result


def visible(data, rows):
    """Filtrer uniquement la vue et MQTT, jamais les index matériels."""
    if not rows:
        return data
    disabled = tuple("pulse/%d/" % (i+1) for i,row in enumerate(rows) if not row["enabled"])
    return {k:v for k,v in data.items() if not k.startswith(disabled)} if disabled else data


def required_mask(rows=None):
    if rows is None:
        return 15
    return sum(1 << i for i, row in enumerate(rows) if row["enabled"])


def ready_for(mqtt, journal, rows=None):
    mask = required_mask(rows)
    if not mqtt or journal is None or journal.fault:
        return False
    known = journal.checked
    if getattr(journal, "local_enabled", False) is True:
        if journal.flash_pending or journal.flash_error:
            return False
        if not journal.damaged:
            known = journal.local_mask
    return bool(known & mask == mask)


