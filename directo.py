"""Candidato de laboratorio sin lectura del latch para determinar el brillo."""
from struct import pack,pack_into
import zlib
import led_offline as pr
from firmware import BASE,Error
from espejo import SITES

EXTRA = 0x1c940
RUTAS = {0xf780:False,0xf7ce:True,0xfbaa:False}

def complemento():
    code = bytearray()
    hooks = {}
    refs = []
    def emit(*values):
        code.extend(pack("<"+"H"*len(values),*values))
    for sitio,on in RUTAS.items():
        hooks[sitio] = pr.call(sitio,EXTRA+len(code))
        if sitio!=0xfbaa:
            code.extend(bytes.fromhex(SITES[sitio]))
        # Preservar registros y dirección de retorno. El valor depende de la rama.
        emit(0x650f,0xa000+int(on))
        code.extend(pr.call(EXTRA+len(code),pr.HELPER))
        if sitio==0xfbaa:
            # Recuperar los cuatro registros antes de repetir las cargas originales.
            emit(0x6c0f)
            refs.append(len(code))
            emit(0,0,0x6d00)
        else:
            emit(0x6d0f)
    if len(code)%4:
        emit(0x06c0)
    for off in refs:
        for i,reg in enumerate((0,3)):
            dist = len(code)+4*i-((off+2*i+4)&~3)
            pack_into("<H",code,off+2*i,0x800+(reg<<8)+dist//4)
    code.extend(pack("<II",0x846d5c,0x846030))
    if EXTRA+len(code)>pr.HELPER:
        raise Error("Solapamiento")
    return bytes(code),hooks

def candidato(original):
    app = bytearray(pr.model(original,"1 %"))
    code,hooks = complemento()
    i = EXTRA-BASE
    if any(app[i:i+len(code)]):
        raise Error("Región ocupada")
    app[i:i+len(code)] = code
    for sitio,hook in hooks.items():
        j = sitio-BASE
        if app[j:j+4].hex()!=SITES[sitio]:
            raise Error("Secuencia inesperada")
        app[j:j+4] = hook
    fin = pr.CRC_ADDR-BASE
    pack_into("<II",app,fin,~zlib.crc32(app[:fin])&0xffffffff,sum(app[:fin]))
    return bytes(app)
