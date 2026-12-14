"""Transporte HID del instalador."""
import ctypes as c
import json
import sys
import time
from pathlib import Path
from datetime import datetime
import firmware as fw
import hid_windows as h
import protocolo as p
from privado import recover

BOOT = r"USB\VID_2DC8&PID_3208"
COL = r"HID\VID_2DC8&PID_3208"
ENTER = bytes.fromhex("81 05 00 51 00").ljust(64,b"\0")
IDENT = bytes.fromhex("00 05 08 00 00 00 04 00 00 00 04").ljust(65,b"\0")
EXIT = bytes.fromhex("00 05 07").ljust(65,b"\0")
LOG = None

def require(ok,msg):
    if not ok:
        raise p.Error(msg)

def record(event,**fields):
    line = json.dumps(dict(hora=datetime.now().astimezone().isoformat(timespec="milliseconds"),
                           evento=event,**fields),ensure_ascii=True)
    print(line,flush=True)
    with LOG.open("a",encoding="utf-8") as file:
        file.write(line+"\n")

def port(root):
    matches = [i for i in h.ids() if i.upper().rsplit("\\",1)[0]==root]
    require(len(matches)==1,"Puerto ausente o ambiguo")
    node = h.D()
    h.cm_ok(h.locate(c.byref(node),matches[0],0))
    path = h.property_text(node,0x24)
    require(path and "USB(" in path,"Sin ruta USB física")
    return path

def boot_path(location):
    require(port(BOOT)==location,"Cambió el puerto")
    nodes = [i for i in h.ids() if i.upper().rsplit("\\",1)[0]==COL]
    require(len(nodes)==1,"Colección 3208 no disponible")
    n = h.D()
    h.cm_ok(h.if_size(c.byref(n),h.hid_guid,nodes[0],0))
    buf = c.create_unicode_buffer(n.value)
    h.cm_ok(h.if_list(h.hid_guid,nodes[0],buf,n,0))
    paths = [s for s in buf[:].split("\0") if s]
    require(len(paths)==1 and paths[0].lower().startswith("\\\\?\\hid#vid_2dc8&pid_3208#"),
            "Ruta de arranque inesperada")
    return paths[0]

def check_boot(handle):
    a = h.Attr(c.sizeof(h.Attr))
    require(h.get_attrs(handle,c.byref(a)) and (a.vendor,a.product,a.rev)==(0x2dc8,0x3208,0x200),
            "No coincide el descriptor USB de arranque")
    pp = h.P()
    require(h.get_data(handle,c.byref(pp)),"Sin descriptor HID")
    try:
        caps = (h.w.WORD*32)()
        require(h.get_caps(pp,caps)==0x110000 and tuple(caps[:4])==(1,0x8c,65,65),
                f"Descriptor de arranque inesperado {caps[:4]}")
    finally:
        h.free_data(pp)

def transfer(handle,frame=None):
    # Únicamente las tres constantes completas. La lectura normal usa el filtro original.
    require(frame is None or (type(frame) is bytes and frame in (ENTER,IDENT,EXIT)),
            "Orden no permitida")
    n = 64 if frame==ENTER else 65
    return _io(handle,frame,n)

def _io(handle,frame,n,*,timeout_ms=2000):
    buf = c.create_string_buffer(n)
    if frame is not None:
        buf.raw = frame
    ov,count = h.Overlapped(),h.D()
    ov.event = h.event(None,True,False,None)
    require(ov.event,"Error de evento")
    try:
        fn = h.receive if frame is None else h.send
        if not fn(handle,buf,n,None,c.byref(ov)):
            code = c.get_last_error()
            if code!=997:
                raise c.WinError(code)
            if h.wait(ov.event,timeout_ms)!=0:
                h.cancel(handle,c.byref(ov))
                h.result(handle,c.byref(ov),c.byref(count),True)
                raise p.Error("Tiempo agotado")
        if not h.result(handle,c.byref(ov),c.byref(count),True):
            raise c.WinError(c.get_last_error())
        require(count.value==n,"Transferencia incompleta")
        return buf.raw
    finally:
        h.close(ov.event)

def identify(reply):
    require(len(reply)==65 and reply[:9]==bytes.fromhex("00 00 05 00 00 08 00 02 00")
            and reply[19:21]==b"\x12\x60","Sin identidad 6012 confirmada")

def wait_for(fn):
    deadline = time.monotonic()+35
    while True:
        try:
            return fn()
        except (OSError,p.Error):
            if time.monotonic()>deadline:
                raise
            time.sleep(.25)

def normal(location):
    h.require_target(h.inventory())
    require(port(h.ROOT)==location,"Puerto normal distinto")
    h.path_for_target()
