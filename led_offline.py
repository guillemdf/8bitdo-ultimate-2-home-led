# SPDX-License-Identifier: GPL-3.0-or-later
"""Modelo experimental en memoria para el U2W 1.10. Sin transporte USB ni salida binaria.

Adaptación del planteamiento y de la rutina de sibwase, PR 1, cb3af9d.
Los operandos se codifican según TC32_ARCH_DOCUMENTATION de OpenTC32.
Solo se parte del programa completo original con SHA-256 conocido.
"""
import json
from struct import pack, pack_into
import zlib

from firmware import stock, verify_app, digest, REF
from protocolo import BASE, SIZE, Error

LEVELS = ("Original","0 %","1 %","5 %","10 %","25 %")
HELPER = 0x1c990
CRC_ADDR = 0x1ca60
INPUTS = {
    0xf54a:"0f0b1a4820a18a031a40d787",
    0xf566:"080b194820a20a0312f612fe1a40c787",
    0xf5ca:"1bf419fc",
    0xf5ea:"1bf41afc",
    0xf71c:"10a20a0312f612fe1a40",
}
OLD = {where:bytes.fromhex(value) for where,value in INPUTS.items()}
OLD[HELPER] = bytes(172)

def call(pc, dest):
    """Codifica un tjl TC32, desplazamiento relativo en medias palabras."""
    delta = dest-pc-4
    if delta%2 or not -(1<<22)<=delta<(1<<22):
        raise Error("Salto no representable.")
    return pack("<HH",0x9000 | ((delta>>12)&2047),0x9800 | ((delta>>1)&2047))

def helper(duty):
    """Emisor específico de los cinco desvíos y la rutina PB5. No accede a registros reales."""
    buf = bytearray()
    literals = {
        "pin":0x120, "oen":0x80058a, "en":0x800780, "pwm":0x8007a8,
        "on":(10000<<16)|duty, "off":10000<<16,
        "pop":0xf5c0, "resume_off":0xf5ce, "resume_on":0xf5ee, "blink_ret":0xf506,
    }
    def check(offset):
        if len(buf)!=offset:
            raise Error("Longitud incorrecta de la rutina TC32.")
    def emit(*opcodes):
        buf.extend(pack("<"+"H"*len(opcodes),*opcodes))
    def literal(reg,key):
        addr = 132+4*list(literals).index(key)
        disp = addr-((len(buf)+4)&~3)
        if disp%4 or not 0<=disp<=1020:
            raise Error("Literal fuera de alcance.")
        emit(0x0800|(reg<<8)|(disp//4))
    def jump_link(target):
        buf.extend(call(HELPER+len(buf),target))

    # r0 selecciona encendido o apagado. Solo varía la comparación de PWM5.
    emit(0xa800,0xc001)
    literal(0,"on")
    emit(0x8000)
    literal(0,"off")
    literal(3,"pwm")
    emit(0x5018,0x0770)
    check(16)
    jump_link(HELPER)
    emit(0x6c08,0x069e)   # recuperar LR de la pila del bucle de parpadeo
    literal(3,"blink_ret")
    emit(0x0718)
    for on in (0,1):
        check(28+28*on)
        literal(1,"pin")
        emit(0x028b,0xc105,0xa000|on)
        jump_link(HELPER)
        literal(0,"pop")
        emit(0x0686,0x0770)
        # Para otros pines, reproducir las dos instrucciones sustituidas.
        buf.extend(OLD[0xf5ea if on else 0xf5ca])
        literal(0,"resume_on" if on else "resume_off")
        emit(0x0686,0x0770)
    check(84)
    emit(0x6500)
    buf.extend(OLD[0xf71c])  # conservar activación de PWM4
    literal(0,"pin")
    emit(0xa119)
    jump_link(0x129cc)
    for name,op in (("oen",0x038a),("en",0x030a)):
        literal(3,name)
        emit(0x481a,0xa120,op,0x401a)
    literal(0,"off")
    literal(3,"pwm")
    emit(0x5018,0x6d00)
    check(132)
    for v in literals.values():
        buf.extend(pack("<I",v))
    check(172)
    return bytes(buf)

def edits(level):
    if level not in LEVELS:
        raise Error("Nivel fuera de la lista de pruebas.")
    if level=="Original":
        return {}
    duty = int(level.split()[0])*100
    padding = pack("<H",0x06c0)
    result = {HELPER:helper(duty),0xf5ca:call(0xf5ca,HELPER+28),
              0xf5ea:call(0xf5ea,HELPER+56),0xf71c:call(0xf71c,HELPER+84)+padding*3}
    for on,addr in enumerate((0xf54a,0xf566)):
        result[addr] = (pack("<HH",0x6500,0xa000|on)
                        +call(addr+4,HELPER+16)+padding*(2+on*2))
    return result

def model(data,level):
    if verify_app(data)["firmware"]!="1.10":
        raise Error("El diseño necesita exactamente la aplicación U2W 1.10.")
    if data[0xf726-BASE:0xf728-BASE]!=b"\x00\x6d":
        raise Error("Falta el retorno al final de la inicialización.")
    out = bytearray(data)
    for addr,new in edits(level).items():
        pos = addr-BASE
        if len(new)!=len(OLD[addr]) or data[pos:pos+len(new)]!=OLD[addr]:
            raise Error(f"Contenido inesperado en {addr:#x}.")
        out[pos:pos+len(new)] = new
    end = CRC_ADDR-BASE
    crc = zlib.crc32(out[:end])^0xffffffff
    total = sum(out[:end])&0xffffffff
    pack_into("<II",out,end,crc,total)
    return bytes(out)

def restore_in_memory(candidate,original,level):
    """Reconstrucción comprobada del original, sin emitir un archivo instalable."""
    if len(candidate)!=SIZE or candidate!=model(original,level):
        raise Error("Se ha alterado el candidato de simulación.")
    restored = bytearray(candidate)
    for addr,n in [(k,len(v)) for k,v in OLD.items()]+[(CRC_ADDR,8)]:
        off = addr-BASE
        restored[off:off+n] = original[off:off+n]
    if digest(restored)!=REF[110][1]:
        raise Error("No se pudo reconstruir el original.")
    return bytes(restored)

def simulate(level,original=None):
    if original is None:
        original = stock()
    candidate = model(original,level)
    allowed = {k+i for k,v in OLD.items() for i in range(len(v))} | set(range(CRC_ADDR,CRC_ADDR+8))
    changed = {i+BASE for i,(before,after) in enumerate(zip(original,candidate)) if before!=after}
    if not changed<=allowed or len(candidate)!=SIZE:
        raise Error("Cambios fuera de la zona prevista.")
    recovered = restore_in_memory(candidate,original,level)
    if recovered!=original:
        raise Error("No se ha podido volver al estado inicial.")
    return dict(nivel=level,comparacion=None if level=="Original" else int(level.split()[0])*100,
                bytes_distintos=len(changed),sectores=sorted({hex(i&~4095) for i in changed}),
                sha256_simulado=digest(candidate),sha256_reconstruido=digest(recovered),
                probado_en_mando=False)

if __name__=="__main__":
    print(json.dumps([simulate(x) for x in LEVELS],indent=2))
