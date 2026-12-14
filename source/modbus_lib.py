
import time
import ustruct

class ModbusJSY:
    def __init__(self, uart, debug=False, remember=False):
        self.uart = uart
        self.debug = debug
        self.baudrates = [9600, 2400, 4800, 19200, 28800, 38400, 57600, 76800, 115200]
        self.addresses = range(1, 11)
        self.unit_id = None
        self.baudrate = None
        self.cursor = 0
        self.failures = 0
        self.last_error = None
        self.remember = remember
        self.hint = None
        self.good = 0
        if remember:
            try:
                import json
                with open("jsy-link.json") as f:
                    row = json.loads(f.read(80))
                if (type(row) is list and len(row) == 2 and
                        type(row[0]) is int and row[0] in self.baudrates and
                        type(row[1]) is int and row[1] in self.addresses):
                    self.hint = tuple(row)
                    self.unit_id = row[1]
                    self.uart.init(baudrate=row[0])
                    self.baudrate = row[0]
            except (OSError, ValueError, TypeError):
                self.unit_id = self.baudrate = None

    def remember_link(self, baud, addr):
        self.good = min(2, self.good+1)
        if not self.remember or self.good < 2 or self.hint == (baud, addr):
            return
        try:
            import json
            import ota_boot
            ota_boot.atomic("jsy-link.json", json.dumps([baud,addr]).encode())
            self.hint = (baud, addr)
        except (OSError, ValueError, MemoryError):
            # Ne jamais interrompre l'acquisition pour un cache de détection.
            self.remember = False

    def crc16(self, data):
        crc = 0xFFFF
        for pos in data:
            crc ^= pos
            for i in range(8):
                if (crc & 1):
                    crc >>= 1
                    crc ^= 0xA001
                else:
                    crc >>= 1
        return ustruct.pack('<H', crc)

    def _exchange(self, addr, baud):
        # 8N1 : silence intertrame, puis élimination des octets résiduels.
        time.sleep_ms(max(2, (35000 + baud - 1) // baud))
        pending = self.uart.any()
        if pending:
            self.uart.read(pending)
        request = bytes([addr, 3, 0, 0x48, 0, 14])
        if self.uart.write(request + self.crc16(request)) != 8:
            self.last_error = "écriture UART incomplète"
            return None

        # 8 octets aller + 61 retour, 10 bits par octet et marge de traitement.
        budget = 100 + (690000 + baud - 1) // baud
        start = time.ticks_ms()
        buf = bytearray()
        self.last_error = "délai dépassé"
        while time.ticks_diff(time.ticks_ms(), start) < budget:
            count = self.uart.any()
            if not count:
                time.sleep_ms(2)
                continue
            chunk = self.uart.read(min(count, 64))
            if not chunk:
                continue
            buf.extend(chunk)
            # Retrouver l'en-tête après bruit, écho ou CRC incorrect.
            while len(buf) >= 3:
                if buf[0] != addr:
                    buf = buf[1:]
                    continue
                if buf[1] == 0x83:
                    size = 5
                elif buf[1] == 3 and buf[2] == 56:
                    size = 61
                else:
                    buf = buf[1:]
                    continue
                if len(buf) < size:
                    break
                if self.crc16(buf[:size-2]) != buf[size-2:size]:
                    self.last_error = "CRC incorrect"
                    buf = buf[1:]
                    continue
                if size == 5:
                    self.last_error = "exception Modbus %d" % buf[2]
                    return None
                self.last_error = None
                return buf[:size]
        return None

    def read_data(self):
        # Un seul essai par passage dans la boucle réseau, même sans module.
        scanning = self.unit_id is None
        if scanning:
            n = len(self.addresses)
            baud = self.baudrates[self.cursor // n]
            addr = self.addresses[self.cursor % n]
            self.cursor = (self.cursor + 1) % (n * len(self.baudrates))
        else:
            addr, baud = self.unit_id, self.baudrate
        try:
            if baud != self.baudrate:
                self.uart.init(baudrate=baud)
                self.baudrate = baud
            response = self._exchange(addr, baud)
        except (OSError, ValueError):
            self.last_error = "erreur UART"
            self.baudrate = None
            self.unit_id = None
            response = None
        if response is None:
            self.good = 0
            if self.debug:
                print("JSY", baud, addr, self.last_error)
            if not scanning:
                self.failures += 1
                if self.failures >= 3:
                    self.unit_id = None
                    self.baudrate = None
                    self.cursor = 0
                    self.failures = 0
            return None
        self.unit_id = addr
        self.failures = 0
        self.remember_link(baud, addr)
        if scanning and self.debug:
            print("JSY détecté", baud, "ID", addr)
        return self.parse_data(response)

    def parse_data(self, response):
        data = {}
        raw = response[3:3+56]
        vals = [ustruct.unpack(">I", raw[i:i+4])[0] for i in range(0, len(raw), 4)]

        sens = vals[6]
        ch1_sign = -1 if (sens >> 24) == 1 else 1
        ch2_sign = -1 if ((sens >> 16) & 0xFF) == 1 else 1

        data["ch1_voltage"] = round(vals[0] / 10000, 1)
        data["ch1_current"] = round(vals[1] / 10000, 1)
        data["ch1_power"] = ch1_sign * int(vals[2] / 10000)
        data["ch1_energy_pos"] = round(vals[3] / 10000, 3)
        data["ch1_power_factor"] = round(vals[4] / 1000, 2)
        data["ch1_energy_neg"] = round(vals[5] / 10000, 3)
        data["frequency"] = round(vals[7] / 100, 1)

        data["ch2_voltage"] = round(vals[8] / 10000, 1)
        data["ch2_current"] = round(vals[9] / 10000, 1)
        data["ch2_power"] = ch2_sign * int(vals[10] / 10000)
        data["ch2_energy_pos"] = round(vals[11] / 10000, 3)
        data["ch2_power_factor"] = round(vals[12] / 1000, 2)
        data["ch2_energy_neg"] = round(vals[13] / 10000, 3)
        return data
