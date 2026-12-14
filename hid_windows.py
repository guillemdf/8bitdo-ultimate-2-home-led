"""Inventario PnP y transporte HID nativo para el U2W por cable. Sin WinUSB ni drivers nuevos."""
import ctypes as c
from ctypes import wintypes as w
from contextlib import contextmanager
import re
import uuid
from hashlib import sha256

from protocolo import validar_peticion, Error

def api(lib, name, result, *parameters):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = parameters, result
    return fn

P, D, H, S = c.c_void_p, w.DWORD, w.HANDLE, w.LPWSTR
PD = c.POINTER(D)
cfg = c.WinDLL("cfgmgr32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
hid = c.WinDLL("hid", use_last_error=True)
get_size = api(cfg, "CM_Get_Device_ID_List_SizeW", D, PD, S, D)
get_list = api(cfg, "CM_Get_Device_ID_ListW", D, S, S, D, D)
locate = api(cfg, "CM_Locate_DevNodeW", D, PD, S, D)
prop = api(cfg, "CM_Get_DevNode_Registry_PropertyW", D, D, D, PD, P, PD, D)
devprop = api(cfg, "CM_Get_DevNode_PropertyW", D, D, P, PD, P, PD, D)
if_size = api(cfg, "CM_Get_Device_Interface_List_SizeW", D, PD, P, S, D)
if_list = api(cfg, "CM_Get_Device_Interface_ListW", D, P, S, S, D, D)
hid_guid = uuid.UUID("4d1e55b2-f16f-11cf-88cb-001111000030").bytes_le
bus_desc = uuid.UUID("540b947e-8b40-45bc-a8a2-6a0b894cbda2").bytes_le + (4).to_bytes(4,"little")
open_file = api(kernel, "CreateFileW", H, S, D, D, P, D, D, H)
close = api(kernel, "CloseHandle", w.BOOL, H)
get_attrs = api(hid, "HidD_GetAttributes", c.c_ubyte, H, P)
get_data = api(hid, "HidD_GetPreparsedData", c.c_ubyte, H, c.POINTER(P))
free_data = api(hid, "HidD_FreePreparsedData", c.c_ubyte, P)
get_caps = api(hid, "HidP_GetCaps", w.LONG, P, P)

class Attr(c.Structure):
    _fields_ = [("size",D),("vendor",w.WORD),("product",w.WORD),("rev",w.WORD)]

def cm_ok(status):
    if status:
        raise Error(f"Windows no pudo enumerar los dispositivos (CM {status:#x}).")

def ids():
    size = D()
    cm_ok(get_size(c.byref(size), None, 0x100))  # CM_GETIDLIST_FILTER_PRESENT
    buf = c.create_unicode_buffer(size.value)
    cm_ok(get_list(None, buf, size, 0x100))
    return sorted(item for item in buf[:].split("\0")
                  if re.match(r"^(USB|HID)\\VID_2DC8&PID_", item, re.I))

def property_text(node, key):
    buf, kind = c.create_unicode_buffer(4096), D()
    size = D(c.sizeof(buf))
    args = node,key,c.byref(kind),buf,c.byref(size),0
    status = devprop(*args) if key == bus_desc else prop(*args)
    if status:
        return ""
    return " ".join(buf[:size.value//2].rstrip("\0").split("\0"))

CABLE = None

def conexion(item):
    key = sha256(item.upper().encode()).hexdigest()
    return {CABLE:"cable"}.get(key,"sin identificar")

def inventory():
    rows = []
    for item in ids():
        node = D()
        cm_ok(locate(c.byref(node),item,0))
        hw = property_text(node,2).upper()
        rev = re.search("REV_([0-9A-F]{4})", hw)
        usage = re.search("UP:([0-9A-F]{4})_U:([0-9A-F]{4})", hw)
        rows.append(dict(id=item.rsplit("\\",1)[0].upper(),
                         enlace=conexion(item) if item.upper().startswith(ROOT+"\\") else "",
                         revision=rev[1] if rev else "",
                         uso="/".join(usage.groups()) if usage else "",
                         servicio=property_text(node,5),
                         nombre=property_text(node,bus_desc)))
    return rows

ROOT = r"USB\VID_2DC8&PID_310B"
TARGET = r"HID\VID_2DC8&PID_310B&MI_02"

def require_target(rows):
    parents = [r for r in rows if r["id"] == ROOT]
    targets = [r for r in rows if r["id"] == TARGET]
    if len(parents)!=1 or len(targets)!=1:
        raise Error("Se necesita un único Ultimate 2 Wireless por USB directo en XInput (310B).")
    if parents[0].get("enlace")!="cable":
        raise Error("Receptor activo o unidad desconocida. Acceso HID bloqueado.")
    if (parents[0]["nombre"] != "8BitDo Ultimate 2 Wireless Controller for PC"
            or parents[0]["revision"] != "0114" or targets[0]["uso"] != "FF7A/0001"
            or targets[0]["revision"] != "0114"):
        raise Error("Nombre, revisión USB o colección de fabricante sin verificar. Lectura bloqueada.")

def path_for_target():
    require_target(inventory())
    nodes = [s for s in ids() if s.upper().rsplit("\\",1)[0] == TARGET]
    if len(nodes)!=1:
        raise Error("Ha cambiado la conexión USB.")
    n = D()
    cm_ok(if_size(c.byref(n),hid_guid,nodes[0],0))
    buf = c.create_unicode_buffer(n.value)
    cm_ok(if_list(hid_guid,nodes[0],buf,n,0))
    paths = [s for s in buf[:].split("\0") if s]
    if len(paths)!=1 or not paths[0].lower().startswith("\\\\?\\hid#vid_2dc8&pid_310b&mi_02#"):
        raise Error("Ruta HID ambigua o inesperada.")
    return paths[0]

def check_handle(handle):
    a = Attr(c.sizeof(Attr))
    pp = P()
    if not get_attrs(handle,c.byref(a)) or (a.vendor,a.product,a.rev)!=(0x2dc8,0x310b,0x114):
        raise Error("Identidad HID incorrecta.")
    if not get_data(handle,c.byref(pp)):
        raise Error("No se pudo consultar el descriptor HID.")
    try:
        caps = (w.WORD*32)()
        if get_caps(pp,caps)!=0x110000 or tuple(caps[:4])!=(1,0xff7a,64,64):
            raise Error(f"Descriptor HID inesperado (uso, página, entrada, salida) {caps[:4]}")
    finally:
        free_data(pp)

@contextmanager
def opened(access=0):
    handle = open_file(path_for_target(),access,3,None,3,0x40000000,None)
    if handle == P(-1).value:
        raise Error(f"No se pudo abrir la colección HID. Código Windows {c.get_last_error()}.")
    try:
        check_handle(handle)
        require_target(inventory())
        yield handle
    finally:
        close(handle)

class Overlapped(c.Structure):
    _fields_ = [("internal",P),("high",P),("pos",c.c_uint64),("event",H)]

event = api(kernel,"CreateEventW",H,P,w.BOOL,w.BOOL,S)
result = api(kernel,"GetOverlappedResult",w.BOOL,H,P,PD,w.BOOL)
wait = api(kernel,"WaitForSingleObject",D,H,D)
cancel = api(kernel,"CancelIoEx",w.BOOL,H,P)
send = api(kernel,"WriteFile",w.BOOL,H,P,D,PD,P)
receive = api(kernel,"ReadFile",w.BOOL,H,P,D,PD,P)

def _transfer(handle, request=None):
    if request is not None:
        validar_peticion(request)
    buf = c.create_string_buffer(64)
    if request is not None:
        buf.raw = request
    ov, count = Overlapped(), D()
    ov.event = event(None,True,False,None)
    if not ov.event:
        raise c.WinError(c.get_last_error())
    try:
        func = receive if request is None else send
        if not func(handle,buf,64,None,c.byref(ov)):
            code = c.get_last_error()
            if code!=997:
                raise c.WinError(code)
            if wait(ov.event,1200)!=0:
                cancel(handle,c.byref(ov))
                result(handle,c.byref(ov),c.byref(count),True)
                raise Error("Tiempo de espera agotado. Se ha detenido la lectura.")
        if not result(handle,c.byref(ov),c.byref(count),True):
            raise c.WinError(c.get_last_error())
        if count.value!=64:
            raise Error("Transferencia HID incompleta.")
        return buf.raw
    finally:
        close(ov.event)

@contextmanager
def consultas():
    from protocolo import respuesta
    with opened(0xc0000000) as handle:  # acceso a informes de entrada y salida de HID
        def ask(frame):
            validar_peticion(frame)
            _transfer(handle,frame)
            return respuesta(frame,_transfer(handle))
        yield ask
