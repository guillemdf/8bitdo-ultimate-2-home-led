"""Análisis local. Solo se identifica como original la aplicación con hash conocido."""
from hashlib import sha256
from pathlib import Path
import struct
import zlib

from protocolo import BASE, END, SIZE, TOTAL, CHUNK, MUESTRAS, Error, lectura, identificar

REF = {
    109: ("f754df15d0a3fde833f231c7d9d585490e22adfe9145a8dc1b7c85ab5515cbc1",
          "6a2ff4de75982f398a2d19a57f1c43f1bda98e4154f1e3b9686ee41678c7b3a1",0x17a44),
    110: ("968edee528c23d56e2059288f90c109fa5135f060de5b403e72d0b6c50f5eb87",
          "43d8cd222586f8a118d867cb60b0711dee504aed1354d548958d0e985dac30e7",0x17a64)
}
BOOT_REF = "faab5fff75e88556749d15980f84926592fc04329da2866e9af36919af529fa5"
import os
HASH_DIRECTO = "4f6dba7b224906802b6cf1f4c0c1b5434244158b5cd59e42531803e5737e508b"

def digest(data):
    return sha256(data).hexdigest()

def verify_app(data):
    return describe_app(data,permitir_directo=False)

def describe_app(data,*,permitir_directo=True):
    if len(data)!=SIZE or data[8:12]!=b"KNLT" or data[28:31]!=b"\x12\x60\x01":
        raise Error("Formato del programa o modelo incorrecto.")
    ver = int.from_bytes(data[2:4],"little")
    n = struct.unpack_from("<I",data,24)[0]
    if ver not in REF or n != REF[ver][2]:
        raise Error("Versión o longitud sin referencia.")
    crc = zlib.crc32(data[:n-4]) ^ 0xffffffff
    total = sum(data[:n-4]) & 0xffffffff
    if struct.unpack_from("<II",data,n-4)!=(crc,total):
        raise Error("CRC o suma de arranque incorrectos.")
    directo = permitir_directo and ver==110 and digest(data)==HASH_DIRECTO
    if not directo and digest(data)!=REF[ver][1]:
        raise Error("El SHA-256 completo difiere de la imagen de referencia.")
    return {"variante":"Directo 1 % experimental" if directo else "Original de fábrica",
            "firmware":f"{ver/100:.2f}", "bytes_app":len(data), "sha256_app":digest(data),
            "crc":f"{crc:08x}","suma":f"{total:08x}", "hsize":hex(n)}

def unpack_dat(wrapper):
    if len(wrapper)!=28+SIZE:
        raise Error("Tamaño DAT inesperado.")
    version,addr,size,pid = struct.unpack_from("<4I",wrapper)
    if version not in REF or (addr,size,pid)!=(BASE,SIZE,0x6012):
        raise Error("El contenedor no corresponde al Ultimate 2 Wireless.")
    if digest(wrapper)!=REF[version][0]:
        raise Error("SHA-256 del DAT desconocido.")
    verify_app(wrapper[28:])
    return wrapper[28:]

def stock(version=110):
    if not os.getenv("U2W_DAT"):
        raise Error("Define U2W_DAT con la ruta del DAT oficial 1.10 para simular.")
    file = Path(os.environ["U2W_DAT"])
    content = unpack_dat(file.read_bytes())
    if digest(content)!=REF[version][1]:
        raise Error("La versión del fichero no coincide con la solicitada.")
    return content

def inspect_dump(data,*,permitir_directo=False):
    if len(data)!=TOTAL or data[:BASE] in (bytes(BASE),b"\xff"*BASE):
        raise Error("Volcado de tamaño incorrecto o con arranque vacío.")
    report = describe_app(data[BASE:BASE+SIZE],permitir_directo=permitir_directo)
    rec = data[0x31000:0x31024]
    pending = (rec[24:28]==bytes.fromhex("6c4db1ae")
               and 1<=int.from_bytes(rec[32:36],"little")<=0x3efff)
    bhash = digest(data[0x32000:0x32000+SIZE])
    bver = next((f"{v/100:.2f}" for v,ref in REF.items() if ref[1]==bhash),"sin coincidencia")
    return dict(report, bytes_flash=len(data), sha256_copia=digest(data),
                sha256_boot=digest(data[:BASE]), boot_referencia=digest(data[:BASE])==BOOT_REF,
                cola_ff=data[BASE+SIZE:END]==b"\xff"*(END-BASE-SIZE),
                actualizacion_pendiente=pending, banco_b=bver, sha256_b=bhash)

def read_range(ask, start, size, progress=lambda n:None):
    out = bytearray()
    for pos in range(start,start+size,CHUNK):
        n = min(CHUNK,start+size-pos)
        piece = ask(lectura(pos,n))
        if len(piece)!=n:
            raise Error("Lectura incompleta. No se guarda la copia.")
        out.extend(piece)
        if len(out)%16384<CHUNK or len(out)==size:
            progress(len(out))
    return bytes(out)

def double_read(ask, progress=lambda n:None):
    ident = identificar(ask)
    a = read_range(ask,0,TOTAL,progress)
    coincide = digest(a[BASE:BASE+SIZE])==REF[110][1]
    if not coincide and digest(a[BASE:BASE+SIZE])!=HASH_DIRECTO:
        raise Error("El programa difiere del DAT verificado. Lectura detenida.")
    report = inspect_dump(a,permitir_directo=True)
    b = read_range(ask,0,TOTAL,lambda n:progress(n+TOTAL))
    if a!=b:
        raise Error("Las dos lecturas difieren. Se descartan ambas.")
    samples = [a[s:s+16] for s in MUESTRAS]
    if len(set(samples))<2 or all(a[TOTAL//2+s:TOTAL//2+s+16]==v for s,v in zip(MUESTRAS,samples)):
        raise Error("No se puede determinar la capacidad de la memoria.")
    if not all(ask(lectura(TOTAL+s,16))==v for s,v in zip(MUESTRAS,samples)):
        raise Error("La memoria no se repite a los 512 KiB. No se puede verificar el tamaño.")
    return a,dict(report,identificacion=ident,lecturas_identicas=2,comparacion_dat=coincide,
                  muestras_alias=3)
