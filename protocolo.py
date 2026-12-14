"""Consultas del firmware de fábrica. Este módulo no usa ninguna API USB."""
from struct import pack_into, unpack_from

class Error(Exception):
    pass

INFO = bytes.fromhex("81 05 00 21 01").ljust(64,b"\0")
TOTAL = 0x80000
BASE = 0x5000
SIZE = 0x23800
END = 0x29000
CHUNK = 46
MUESTRAS = (0,0x800,0x2000)

def lectura(addr, n):
    # Mismas tres sondas de alias que u2w_backup.core.flash_size. Solo 16 bytes.
    mirror = n==16 and addr-TOTAL in MUESTRAS
    if not mirror and not (1 <= n <= CHUNK and 0 <= addr <= TOTAL-n):
        raise Error("Lectura fuera de los límites.")
    frame = bytearray(64)
    frame[:3] = bytes.fromhex("81 05 05")
    pack_into("<H",frame,6,n)
    pack_into("<I",frame,14,addr)
    return bytes(frame)

def validar_peticion(frame):
    if type(frame) is not bytes or len(frame)!=64:
        raise Error("Informe HID inválido.")
    if frame == INFO:
        return
    if frame != lectura(int.from_bytes(frame[14:18],"little"),int.from_bytes(frame[6:8],"little")):
        raise Error("Solo se admiten las dos consultas de lectura revisadas.")

def respuesta(frame, reply):
    validar_peticion(frame)
    if len(reply)!=64:
        raise Error("Longitud incorrecta en la respuesta.")
    if frame == INFO:
        if reply[:2]!=b"\x02\x22":
            raise Error("Respuesta de versión desconocida.")
        return dict(version=unpack_from("<H",reply,2)[0], beta=reply[4], edicion=reply[6])
    if (reply[:3]!=b"\x02\x05\x00" or reply[4:6]!=b"\x05\x00"
            or reply[6:8]!=frame[6:8] or reply[14:18]!=frame[14:18]):
        raise Error("Error de estado o eco de lectura inesperado.")
    return reply[18:18+frame[6]]

def identificar(ask):
    info = ask(INFO)
    if (info["version"],info["beta"]) != (110,0):
        raise Error(f"Versión leída {info['version']/100:.2f} beta {info['beta']}. Se requiere 1.10 estable.")
    header = ask(lectura(BASE,32))
    if (header[8:12]!=b"KNLT" or header[2:4]!=b"\x6e\x00" or header[28:31]!=b"\x12\x60\x01"
            or unpack_from("<I",header,24)[0]!=0x17a64):
        raise Error("La cabecera del banco A no coincide con el U2W 1.10.")
    return dict(info, pid_logico="6012", firma="KNLT", hsize="0x17A64")
