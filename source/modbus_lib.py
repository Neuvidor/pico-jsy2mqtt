
import time
import ustruct

class ModbusJSY:
    def __init__(self, uart, debug=False, remember=False):
        self.uart = uart
        self.debug = debug
        self.configured = self.started = self.lost_at = self.target = None
        self.phase = "idle"
        self.mean_ms = 0
        self.hold_ms = 30000
        self.stats = dict(requests=0, valid=0, timeouts=0, incomplete=0,
                          crc_errors=0, invalid=0, exceptions=0, io_errors=0,
                          rx_bytes=0, last_ms=0, max_ms=0)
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
            self.baudrates[:3] = [4800,9600,2400]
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
                    self.baudrate = self.configured = row[0]
            except (OSError, ValueError, TypeError):
                self.unit_id = self.baudrate = None
            if self.unit_id is None:
                self.unit_id, self.baudrate = 1, 4800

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

    def diagnostics(self):
        return dict(self.stats, baud=self.baudrate, address=self.unit_id,
                    target=self.target, state=self.phase, error=self.last_error,
                    mean_ms=self.mean_ms, consecutive_errors=self.failures)

    def finish(self, now, frame=None, reason=None):
        self.phase = "idle"
        stats = self.stats
        if frame is None:
            self.good = 0
            stats[reason] += 1
            self.last_error = reason
            if self.unit_id is not None:
                self.failures += 1
                if self.lost_at is None:
                    self.lost_at = now
                if time.ticks_diff(now, self.lost_at) >= self.hold_ms:
                    self.unit_id = None
                    self.cursor = 0
                    self.failures = 0
                    self.lost_at = None
                    if self.debug:
                        print("JSY: reprise du balayage")
            return False
        elapsed = time.ticks_diff(now, self.sent_at)
        stats["valid"] += 1
        stats["last_ms"] = elapsed
        stats["max_ms"] = max(elapsed, stats["max_ms"])
        self.mean_ms += (elapsed-self.mean_ms)/stats["valid"]
        if self.debug and self.good == 0 and self.unit_id is None:
            print("JSY détecté", self.baudrate, "ID", self.target)
        self.unit_id = self.target
        self.failures = 0
        self.lost_at = self.last_error = None
        self.remember_link(self.baudrate, self.target)
        return self.parse_data(frame)

    def poll(self, now, interval=350):
        # None = transaction en cours, False = échec terminé, dict = mesure.
        try:
            if self.phase == "idle":
                if self.started is not None and time.ticks_diff(now, self.started) < interval:
                    return None
                self.started = now
                if self.unit_id is None:
                    n = len(self.addresses)
                    baud = self.baudrates[self.cursor // n]
                    self.target = self.addresses[self.cursor % n]
                    self.cursor = (self.cursor+1) % (n*len(self.baudrates))
                else:
                    baud, self.target = self.baudrate, self.unit_id
                if self.configured != baud:
                    self.uart.init(baudrate=baud)
                    self.configured = baud
                self.baudrate = baud
                self.phase = "silence"
                return None
            if self.phase == "silence":
                if time.ticks_diff(now, self.started) < max(2, (35000+self.baudrate-1)//self.baudrate):
                    return None
                pending = self.uart.any()
                if pending:
                    self.uart.read(min(256,pending))
                request = bytes([self.target,3,0,0x48,0,14])
                if self.uart.write(request+self.crc16(request)) != 8:
                    return self.finish(now, reason="io_errors")
                self.stats["requests"] += 1
                self.sent_at = now
                self.budget = 150 + (690000+self.baudrate-1)//self.baudrate
                self.buf = bytearray()
                self.received = 0
                self.bad_crc = False
                self.phase = "rx"
                return None
            count = self.uart.any()
            if count:
                chunk = self.uart.read(min(count, 96))
                if chunk:
                    self.received += len(chunk)
                    self.stats["rx_bytes"] += len(chunk)
                    self.buf.extend(chunk)
                    buf = self.buf
                    pos = 0
                    while len(buf)-pos >= 3:
                        if buf[pos] != self.target or not (buf[pos+1] == 0x83 or (buf[pos+1] == 3 and buf[pos+2] == 56)):
                            pos += 1
                            continue
                        size = 5 if buf[pos+1] == 0x83 else 61
                        if len(buf)-pos < size:
                            break
                        end = pos+size
                        if self.crc16(buf[pos:end-2]) != buf[end-2:end]:
                            self.stats["crc_errors"] += 1
                            self.bad_crc = True
                            pos += 1
                            continue
                        if size == 5:
                            return self.finish(now, reason="exceptions")
                        return self.finish(now, buf[pos:end])
                    if pos:
                        self.buf = buf[pos:]
            if time.ticks_diff(now, self.sent_at) >= self.budget:
                reason = "invalid" if self.bad_crc else ("incomplete" if self.received else "timeouts")
                return self.finish(now, reason=reason)
        except (OSError, ValueError):
            self.configured = None
            if not self.remember:
                self.unit_id = None
            return self.finish(now, reason="io_errors")
        return None

    def read_data(self):
        # Adaptateur pour les tests synchrones. Sur la carte seul poll est appelé.
        while True:
            result = self.poll(time.ticks_ms(), 0)
            if result is not None:
                return result or None
            time.sleep_ms(2)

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
