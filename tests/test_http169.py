"""Simulation d'un serveur sollicité rarement et de débits variables."""
import os, sys, json
from unittest.mock import Mock
sys.path.insert(0,os.path.abspath("source"))
os.chdir("source")
from dashboard import Dashboard
page = open("index.html","rb").read()


class Link:
    def __init__(self, path, limit, pause):
        self.input = b"GET "+path+b" HTTP/1.1\r\nHost: local\r\n\r\n"
        self.output = bytearray()
        self.limit, self.pause, self.calls = limit, pause, 0

    def recv(self,n):
        if not self.input:
            raise OSError(11)
        data,self.input = self.input[:n],self.input[n:]
        return data

    def send(self,data):
        self.calls += 1
        if self.pause and self.calls % self.pause == 0:
            raise OSError(11)
        n=min(self.limit,len(data))
        self.output.extend(data[:n])
        return n

    def close(self):
        pass

    def setblocking(self,flag):
        assert not flag


def run(path, period, limit=1024, pause=0, empty=False):
    w=Dashboard(0,"","rtc","1.6.9")
    w.server.close()
    w.server=Mock()
    link=Link(path,limit,pause)
    if empty:
        link.input=b"GET /"
    w.server.accept.return_value=(link,None)
    w.now=lambda:now
    for now in range(0,22000,period):
        w.poll({"frequency":50},True,{})
        if not w.stream:
            return bytes(link.output),w.last_transfer
    raise AssertionError("Session bloquée")


for period in (10,100,170,350):
    for path in (b"/",b"/state"):
        data,info=run(path,period)
        head,body=data.split(b"\r\n\r\n",1)
        assert info["result"]=="ok" and info["sent"]==len(data)
        assert b"Content-Length: "+str(len(body)).encode()+b"\r\n" in head
        if path==b"/":
            assert body==page
        else:
            assert json.loads(body)["version"]=="1.6.9"
data,info=run(b"/",100,256,3)
assert data.endswith(page) and info["ms"]>2000
assert run(b"/",100,1024,1)[1]["result"]=="no_progress"
assert run(b"/",100,empty=True)[1]["result"]=="request_timeout"
assert run(b"/",100,1)[1]["result"]=="total_timeout"
print("OK - page et état complets, envois partiels, trois temporisations")
