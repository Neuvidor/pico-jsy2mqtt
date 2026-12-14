"""Quatre index matériels indépendants sur ESP32 classique."""
LIMIT = 32767


class PulseInput:
    def __init__(self, number, settings):
        from esp32 import PCNT
        from machine import Pin
        gpio, edge, ticks, weight, unit = settings
        if edge not in ("rising", "falling") or not 1 <= ticks <= 1023:
            raise ValueError("Front ou filtre PCNT invalide")
        parts = weight.split(".")
        if len(parts) > 2 or not all(p.isdigit() for p in parts) or not unit:
            raise ValueError("Poids ou unité invalide")
        self.factor = int("".join(parts))
        if self.factor <= 0:
            raise ValueError("Poids positif requis")
        self.decimals = len(parts[1]) if len(parts) == 2 else 0
        self.unit = unit
        self.prefix = "pulse/%d/" % (number + 1)
        self.base = 0
        self.offset = 0
        self.mask = PCNT.IRQ_MAX
        self.edge = edge
        self.pin = pin = Pin(gpio, Pin.IN, Pin.PULL_UP)
        self.hw = PCNT(number, channel=0, pin=pin, filter=ticks, max=LIMIT,
                       rising=PCNT.INCREMENT if edge == "rising" else PCNT.IGNORE,
                       falling=PCNT.INCREMENT if edge == "falling" else PCNT.IGNORE)
        self.irq = self.hw.irq(handler=self._wrap, trigger=self.mask)
        self.hw.start()

    def _wrap(self, counter):
        # value() peut aussi appeler ce gestionnaire pour vider les IRQ.
        if self.irq.flags() & self.mask:
            self.base += LIMIT

    def count(self):
        while True:
            base = self.base
            raw = self.hw.value()
            if base == self.base:
                break
        return self.offset + base + raw

    def snapshot(self, data):
        count = self.count()
        value = str(count * self.factor)
        if self.decimals:
            d = self.decimals
            value = "0" * max(0, d + 1 - len(value)) + value
            value = value[:-d] + "." + value[-d:]
        data[self.prefix + "count"] = count
        data[self.prefix + "total"] = value
        data[self.prefix + "unit"] = self.unit


def build_inputs(settings, reserved):
    if len(settings) != 4:
        raise ValueError("Quatre entrées PCNT requises")
    used = set(reserved)
    for gpio, *_ in settings:
        if gpio in used or gpio not in (4, 13, 14, 18, 19, 23, 25, 26, 27, 32, 33):
            raise ValueError("GPIO PCNT indisponible ou en double")
        used.add(gpio)
    result = []
    for i, row in enumerate(settings):
        print("BOOT PCNT", i, "GPIO", row[0])
        result.append(PulseInput(i, row))
        print("PCNT OK", i)
    return result
