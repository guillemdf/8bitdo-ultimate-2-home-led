"""Variante de laboratorio al 1 %. Sin USB ni exportación de imágenes.

Conserva el estado GPIO decidido por el firmware y lo refleja en PWM5.
Hipótesis por comprobar físicamente: se puede leer el latch con PB5 multiplexado.
"""
import struct
import zlib

from firmware import verify_app, BASE, Error
from led_offline import call, HELPER, CRC_ADDR

SITES = {
    0xf71c: "10a20a0312f612fe1a40",
    0xf736: "2c0b1b48",
    0xf780: "8a031a40",
    0xf7ce: "12fe1a40",
    0xfbaa: "0f080f0b",
}
LITERALS = (0x80058b, 0x27100064, 0x27100000, 0x8007a8, 0x800588,
            0x846d5c, 0x846030, 0x120, 0x80058a, 0x800780)

def assemble():
    code = bytearray()
    labels = {}
    refs = []
    def pc():
        return HELPER+len(code)
    def emit(*values):
        code.extend(struct.pack("<"+"H"*len(values),*values))
    def literal(reg,val):
        refs.append((len(code),reg,val))
        emit(0)
    def sync():
        code.extend(call(pc(),HELPER))

    # Lee el bit 5 sin tocar otros canales. Se preservan r0..r3 y el retorno.
    emit(0x650f)
    literal(0,0x80058b)
    emit(0x4800,0xa120,0x0008,0xa800,0xc001)
    literal(0,0x27100064)
    emit(0x8000)
    literal(0,0x27100000)
    literal(3,0x8007a8)
    emit(0x5018,0x6d0f)

    # La tarea periódica llama a 0xf734 después de actualizar los tres indicadores.
    labels[0xf736] = pc()
    emit(0x6500)
    sync()
    literal(3,0x800588)
    emit(0x481b,0x6d00)

    # Reproduce el final de las dos escrituras directas dentro de la tarea.
    for site in (0xf780,0xf7ce):
        labels[site] = pc()
        code.extend(bytes.fromhex(SITES[site]))
        emit(0x8000 | (((HELPER-pc()-4)//2)&2047))

    # Los otros dos caminos llaman a 0xfba8 tras apagar el bit.
    labels[0xfbaa] = pc()
    emit(0x6500)
    sync()
    literal(0,0x846d5c)
    literal(3,0x846030)
    emit(0x6d00)

    labels[0xf71c] = pc()
    emit(0x6500)
    code.extend(bytes.fromhex(SITES[0xf71c]))
    # Inicializar el comparador antes de conmutar el pin.
    literal(0,0x27100000)
    literal(3,0x8007a8)
    emit(0x5018)
    literal(0,0x120)
    emit(0xa119)
    code.extend(call(pc(),0x129cc))
    for address,op in ((0x80058a,0x038a),(0x800780,0x030a)):
        literal(3,address)
        emit(0x481a,0xa120,op,0x401a)
    emit(0x6d00)
    if pc()%4:
        emit(0x06c0)
    pool = pc()
    for pos,reg,val in refs:
        offset = pool+4*LITERALS.index(val)-((HELPER+pos+4)&~3)
        if offset%4 or not 0<=offset<=1020:
            raise Error("Referencia TC32 inválida")
        struct.pack_into("<H",code,pos,0x800|(reg<<8)|(offset//4))
    code.extend(struct.pack("<10I",*LITERALS))
    if len(code)>172:
        raise Error("Espacio insuficiente")
    return bytes(code),labels

def variante(original):
    if verify_app(original)["firmware"]!="1.10":
        raise Error("Se requiere V1.10 original")
    code,labels = assemble()
    out = bytearray(original)
    pos = HELPER-BASE
    if any(out[pos:pos+len(code)]):
        raise Error("Hueco ocupado")
    out[pos:pos+len(code)] = code
    for site,old in SITES.items():
        pos = site-BASE
        n = len(bytes.fromhex(old))
        if out[pos:pos+n].hex()!=old:
            raise Error("Secuencia de fábrica diferente")
        out[pos:pos+n] = call(site,labels[site])+b"\xc0\x06"*((n-4)//2)
    end = CRC_ADDR-BASE
    struct.pack_into("<II",out,end,~zlib.crc32(out[:end])&0xffffffff,sum(out[:end]))
    return bytes(out)
