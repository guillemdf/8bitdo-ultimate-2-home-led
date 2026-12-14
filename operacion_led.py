"""Motor de la transacción U2W. Sin dependencia de Windows, HID o del sistema de archivos."""
import struct
from selectivo import CONTROL, LED, SUMA, SECTOR, HASH_DIRECTO, Laboratorio, validar
from protocolo import BASE, END, SIZE, TOTAL
from firmware import digest

# Formato de u2c_customfw/protocol/boot.py, con el ID nulo adicional de Windows.
IDENT = bytes.fromhex("00 05 08 00 00 00 04 00 00 00 04").ljust(65,b"\0")
PASOS = 196

def crc16(datos):
    valor = 0xffff
    for byte in datos:
        valor ^= byte
        for _ in range(8):
            valor = (valor>>1) ^ (0xa001 if valor&1 else 0)
    return valor

def lectura(i,n):
    validar(0<=i<=TOTAL-n and 1<=n<=46,"Lectura no permitida")
    return struct.pack("<BBHHHHII",0,5,5,0,n,0,n,i).ljust(65,b"\0")

def codificar(op,destino,ultimo):
    i,b = op.direccion,op.datos
    validar(i//SECTOR*SECTOR in (CONTROL,LED),"Sector no autorizado")
    if b is None:
        validar(not ultimo and i in (CONTROL,LED),"Borrado inválido")
        return struct.pack("<BBHHHHII",0,5,4,0,0,0,SECTOR,i).ljust(65,b"\0")
    n = len(b)
    validar(0<n<=46 and i//256==(i+n-1)//256 and b==destino[i:i+n],"Bloque no previsto")
    validar((i==SUMA and n==4) if ultimo else (i+n<=SUMA or i>=SUMA+4),
            "La suma debe escribirse al final")
    return (struct.pack("<BBHHHHII",0,5,3,0,n,crc16(b),SIZE,i)+b).ljust(65,b"\0")

def intercambiar(canal,peticion):
    r = canal(peticion)
    cmd = peticion[2]
    validar(len(r)==65 and r[:7]==bytes([0,0,5,0,0,cmd,0]) and r[15:19]==peticion[14:18],
            f"Respuesta incorrecta de operación {cmd} en {int.from_bytes(peticion[14:18],'little'):#x}")
    if cmd==8:
        validar(r[7:9]==b"\x02\x00" and r[19:21]==b"\x12\x60","Identidad distinta de 6012")
    if cmd==5:
        validar(r[7:9]==peticion[6:8],"Longitud de lectura incorrecta")
        return r[19:19+peticion[6]]

def leer(canal,i,n):
    return b"".join(intercambiar(canal,lectura(addr,min(46,i+n-addr)))
                    for addr in range(i,i+n,46))

def plan(original,restaurar):
    lab = Laboratorio(original,directo=True)
    validar(digest(lab.candidato[BASE:BASE+SIZE])==HASH_DIRECTO,
            "Copia o variante incorrecta")
    destino,ops = (original,lab.vuelta) if restaurar else (lab.candidato,lab.ida)
    validar(len(ops)==PASOS and [o.direccion for o in ops if o.datos is None]==[CONTROL,LED],
            "Secuencia desconocida")
    frames = tuple(codificar(op,destino,k==PASOS-1) for k,op in enumerate(ops))
    return lab,destino,ops,frames

def previo(lab,actual,restaurar):
    validar(len(actual)==TOTAL and actual[:BASE]==lab.original[:BASE],"Cargador distinto")
    validar(actual[0x31000:0x31034]==lab.original[0x31000:0x31034],"Registro de actualización diferente")
    validar(actual[0x32000:0x56000]==lab.original[0x32000:0x56000],"Banco B distinto")
    validar(actual[0x7c000:0x7c006]==lab.original[0x7c000:0x7c006] and
            actual[0x7e000:0x7e002]==lab.original[0x7e000:0x7e002],"Datos de unidad diferentes")
    if not restaurar:
        validar(actual==lab.original,"La memoria dejó de coincidir con la copia")
    # Los perfiles y emparejamientos posteriores se conservan al restaurar.
    normalizado = actual[:END]+lab.original[END:]
    lab.ejecutar(normalizado,restaurar)

def ejecutar(canal,original,restaurar,control,registrar):
    """El llamante debe comprobar el puerto y autorizar explícitamente la operación.
    Tras un fallo se detiene inmediatamente. Nunca reinicia ni reintenta escrituras.
    """
    lab,destino,ops,frames = plan(original,restaurar)
    intercambiar(canal,IDENT)
    registrar("lectura_previa")
    actual = leer(canal,0,TOTAL)
    previo(lab,actual,restaurar)
    objetivo = destino[:END]+actual[END:]
    if actual==objetivo:
        registrar("ya_verificado")
        return objetivo
    memoria = bytearray(actual)
    control()
    intercambiar(canal,IDENT)
    validar(leer(canal,0x31000,52)==original[0x31000:0x31034],"Cambio de registro antes del borrado")
    registrar("inicio_sectores")
    for k,(op,frame) in enumerate(zip(ops,frames,strict=True)):
        if k==PASOS-1:
            validar(memoria[SUMA:SUMA+4]==b"\xff"*4,"Suma no borrada")
            validar(leer(canal,0,END)==memoria[:END],"Diferencia previa a la suma")
            validar(leer(canal,0x31000,52)==original[0x31000:0x31034],"Cambio de registro")
            control()
            registrar("previo_suma")
        op.aplicar(memoria)
        if k==PASOS-1:
            validar(memoria==objetivo,"El plan no reconstruye el destino")
        intercambiar(canal,frame)
        pos = op.direccion
        n = len(op.datos) if op.datos else SECTOR
        validar(leer(canal,pos,n)==memoria[pos:pos+n],f"Diferencia al releer {pos:#x}")
    validar(leer(canal,0,TOTAL)==objetivo,"La relectura final difiere")
    registrar("flash_verificada")
    return objetivo
