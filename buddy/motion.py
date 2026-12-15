"""Host side of the ESP32 link. A game requests one bounded forward pulse at a time."""
import secrets
import time

def decision(range_cm, range_age_ms, heartbeat_age_ms, permit_fresh=True, new=True, armed=True, estop=False, threshold=30):
    if estop or not armed:
        return "stop"
    if range_cm is None or range_cm <= threshold or not 0 <= range_age_ms <= 150:
        return "stop"
    if not 0 <= heartbeat_age_ms <= 300 or not permit_fresh or not new:
        return "stop"
    return "would_pulse"

class SerialGuard:
    """Single-process link. The MCU times its own challenges, heartbeat and pulse cutoff."""
    def __init__(self, port="", enabled=False, serial_factory=None, clock=time.monotonic):
        self.port,self.enabled,self.factory,self.clock=port,enabled,serial_factory,clock
        self.serial=None
        self.retry_at=self.hello_at=0
        self.buffer=bytearray()
        self.status={"enabled":False,"armed":False,"reason":"stationary","range_cm":None}
        self.session=self.sequence=self.ticket=0
        self.ticket_time=self.status_time=float("-inf")
        self.synced=False

    def _write(self, line):
        data=(line+"\n").encode("ascii")
        if self.serial.write(data)!=len(data):
            raise OSError("Short serial write")

    def _disconnect(self, reason):
        if self.serial is not None:
            try:
                self.serial.close()
            except OSError:
                pass
        self.serial=None
        self.synced=False
        self.ticket=0
        self.buffer.clear()
        self.status={"enabled":False,"armed":False,"reason":reason,"range_cm":None}
        self.retry_at=self.clock()+1.0

    def _line(self, line, now):
        parts=line.split()
        if len(parts)<2 or parts[1]!=str(self.session):
            return
        if parts[0]=="Q" and len(parts)==3:
            ticket=int(parts[2])
            if not 0<ticket<=4294967295:
                return
            self.synced=True
            self.ticket,self.ticket_time=ticket,now
            self._write(f"H {self.session} {ticket}")
        elif parts[0]=="T" and len(parts)==6:
            armed,active,cm=map(int,parts[2:5])
            if armed not in (0,1) or active not in (0,1):
                return
            self.status={"armed":bool(armed),"enabled":bool(active),"reason":parts[5],
                         "range_cm":cm if 0<=cm<=450 else None}
            self.status_time=now

    def tick(self):
        if not self.enabled:
            return
        now=self.clock()
        try:
            if self.serial is None:
                if now<self.retry_at:
                    return
                if self.factory is None:
                    import serial
                    self.factory=serial.Serial
                self.serial=self.factory(self.port,115200,timeout=0,write_timeout=.025)
                self.session=secrets.randbelow(2**31-1)+1
                self.sequence=self.ticket=0
                self.hello_at=0
                self.status={"enabled":False,"armed":False,"reason":"connecting","range_cm":None}
            if not self.synced and now>=self.hello_at:
                self._write(f"N {self.session}")
                self.hello_at=now+.45
            count=min(self.serial.in_waiting,1024)
            if count:
                self.buffer.extend(self.serial.read(count))
            if len(self.buffer)>2048:
                raise OSError("Serial backlog")
            while b"\n" in self.buffer:
                raw,_,rest=self.buffer.partition(b"\n")
                self.buffer=bytearray(rest)
                try:
                    self._line(raw.decode("ascii").strip(),now)
                except (UnicodeError,ValueError):
                    continue
            if self.synced and now-self.ticket_time>.45:
                self._disconnect("link_timeout")
            elif self.synced and now-self.status_time>.4:
                self.status={"enabled":False,"armed":False,"reason":"awaiting_status","range_cm":None}
        except (OSError,ImportError,ValueError):
            self._disconnect("serial_unavailable")

    def pulse(self, created, expires=None, direction="forward"):
        now=self.clock()
        op={"left":"L","right":"R","forward":"P"}.get(direction)
        if (op is None or not self.enabled or not self.synced or not self.status["armed"] or not self.ticket
                or not 0<=now-created<=.30 or now-self.ticket_time>.14 or now-self.status_time>.30
                or (expires is not None and now >= expires)):
            return False
        self.sequence+=1
        try:
            self._write(f"{op} {self.session} {self.sequence} {self.ticket}")
            self.ticket=0
            return True
        except OSError:
            self._disconnect("serial_write")
            return False

    def stop(self):
        self.ticket=0
        self.status["armed"]=False
        self.status["enabled"]=False
        if self.serial is not None:
            try:
                self._write("S")
            except OSError:
                self._disconnect("serial_write")

    def close(self):
        self.stop()
        self._disconnect("closed")
