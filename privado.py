"""Copia local para la cuenta actual de Windows, protegida con DPAPI."""
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
import os
from pathlib import Path
from hashlib import sha256

from protocolo import Error, TOTAL

class Blob(c.Structure):
    _fields_ = [("size", w.DWORD), ("ptr", c.c_void_p)]

def transform(data, encrypt):
    lib = c.WinDLL("crypt32", use_last_error=True)
    fn = lib.CryptProtectData if encrypt else lib.CryptUnprotectData
    p = c.c_void_p
    fn.argtypes = [c.POINTER(Blob),p,p,p,p,w.DWORD,c.POINTER(Blob)]
    fn.restype = w.BOOL
    free = c.WinDLL("kernel32").LocalFree
    free.argtypes,free.restype = [p],p
    buf = c.create_string_buffer(data)
    original, dest = Blob(len(data),c.addressof(buf)),Blob()
    try:
        if not fn(c.byref(original),None,None,None,None,1,c.byref(dest)):
            raise Error(f"DPAPI no pudo procesar la copia (Windows {c.get_last_error()}).")
        return c.string_at(dest.ptr,dest.size)
    finally:
        c.memset(buf,0,len(buf))
        if dest.ptr:
            c.memset(dest.ptr,0,dest.size)
            free(dest.ptr)

def folder():
    return Path(os.environ["LOCALAPPDATA"])/"U2W-Home-LED-Public"/"Copias"

MAGIC = b"U2W1"

def recover(path):
    if path.stat().st_size>TOTAL+4096:
        raise Error("Contenedor demasiado grande.")
    secure = path.read_bytes()
    if not secure.startswith(MAGIC):
        raise Error("Formato de copia desconocido.")
    raw = transform(secure[len(MAGIC):],False)
    if len(raw)!=TOTAL+32 or sha256(raw[32:]).digest()!=raw[:32]:
        raise Error("Copia truncada o dañada.")
    return raw[32:]

def save(data):
    if len(data)!=TOTAL:
        raise Error("Copia incompleta.")
    secure = MAGIC+transform(sha256(data).digest()+data,True)
    base = folder()
    base.mkdir(exist_ok=True,parents=True)
    file = base/datetime.now().strftime("U2W-%Y%m%d-%H%M%S-%f.dpapi")
    with file.open("xb") as f:
        f.write(secure)
        f.flush()
        os.fsync(f.fileno())
    if recover(file)!=data:
        raise Error("No se pudo verificar el archivo guardado.")
    return file
