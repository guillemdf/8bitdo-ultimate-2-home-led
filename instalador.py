"""Instalador experimental Directo 1 % para una única unidad.
Por defecto solo comprueba archivos. Requiere registro local previo con copia.
"""
from argparse import ArgumentParser
from datetime import datetime
import ctypes
import os
import sys
import ciclo_autorizado as c
import lectura_manual as manual
import operacion_led as motor
import selectivo as s
import privado
from protocolo import BASE, END, SIZE, Error, identificar, respuesta
from firmware import digest, read_range

h = c.h
from unidad import copias, registrar_unidad
ACCIONES = ("comprobar","copia","lectura","instalar","restaurar")
CONFIRMAR = {"instalar":"INSTALAR DIRECTO 1% EN MI 310B","restaurar":"RESTAURAR MI V1.10 ORIGINAL"}

def aislado(boot=False):
    rows = h.inventory()
    root = c.BOOT if boot else h.ROOT
    for row in rows:
        node = row["id"]
        if node.startswith("USB\\") and "&MI_" not in node and "&IG_" not in node:
            s.validar(node==root,"Desconecta el receptor y cualquier otro dispositivo 8BitDo")
    if not boot:
        h.require_target(rows)
    return manual.position(root)

def comprobar_cable(handle,esperado):
    def ask(frame):
        h._transfer(handle,frame)
        return respuesta(frame,h._transfer(handle))
    info = identificar(ask)
    s.validar(info["edicion"]==4,"Edición diferente")
    banco = read_range(ask,0,END)
    s.validar(banco==esperado[:END],"El arranque o el banco A han cambiado")
    s.validar(read_range(ask,0x31000,52)==esperado[0x31000:0x31034],"Registro diferente")
    c.record("cable_verificado",sha256_app=digest(banco[BASE:BASE+SIZE]),edicion=4)

def arranque():
    location = aislado(True)
    path = c.boot_path(location)
    handle = h.open_file(path,0xc0000000,0,None,3,0x40000000,None)
    s.validar(handle!=h.P(-1).value,"Windows no permite abrir el cargador")
    try:
        c.check_boot(handle)
        aislado(True)
    except BaseException:
        h.close(handle)
        raise
    return handle

def iniciar(accion,frase=None):
    s.validar(accion in ACCIONES,"Acción desconocida")
    if accion=="copia":
        registrar_unidad()
        return
    if accion in CONFIRMAR:
        s.validar(frase==CONFIRMAR[accion],"Falta autorización específica")
    c.LOG = privado.folder()/"instalador.jsonl"
    original = copias()
    restaurar = accion=="restaurar"
    lab,destino,_,_ = motor.plan(original,restaurar)
    if accion=="comprobar":
        print(lab.ensayo())
        return
    if accion=="lectura":
        aislado()
        with h.opened(0xc0000000) as cable:
            comprobar_cable(cable,original)
        return
    # Se exige entrada manual en recuperación si la aplicación no funciona.
    manual_boot = any(row["id"]==c.BOOT for row in h.inventory())
    if manual_boot:
        s.validar(restaurar,"Para instalar debe verificarse primero el mando por cable")
        location = aislado(True)
    else:
        location = aislado()
    log = privado.folder()/"operacion-led.pendiente"
    if not restaurar:
        s.validar(not log.exists(),"Hay una operación pendiente. Revisar antes de continuar")
    kernel = ctypes.WinDLL("kernel32",use_last_error=True)
    prevent = h.api(kernel,"SetThreadExecutionState",h.D,h.D)
    s.validar(prevent(0x80000001),"No se pudo impedir la suspensión por inactividad")
    try:
        c.record("operacion_autorizada",accion=accion,destino=digest(destino[BASE:BASE+SIZE]))
        if not manual_boot:
            with h.opened(0xc0000000) as cable:
                comprobar_cable(cable,lab.candidato if restaurar else original)
                aislado()
                try:
                    c.transfer(cable,c.ENTER)
                except (Error,OSError):
                    c.record("esperando_reenumeracion")
        handle = c.wait_for(arranque)
        try:
            def canal(frame):
                s.validar(type(frame) is bytes and len(frame)==65 and frame[:2]==b"\x00\x05"
                          and frame[2] in (3,4,5,8),"Orden no contemplada")
                c._io(handle,frame,65)
                return c._io(handle,None,65,timeout_ms=10000 if frame[2]==4 else 2000)
            def registrar(evento):
                if evento=="inicio_sectores":
                    with log.open("w" if restaurar else "x",encoding="utf-8") as f:
                        f.write(datetime.now().isoformat()+" "+accion+"\n")
                        f.flush()
                        os.fsync(f.fileno())
                c.record(evento)
            verificado = motor.ejecutar(canal,original,restaurar,lambda:aislado(True),registrar)
            s.validar(verificado[:END]==destino[:END],"No se autoriza el reinicio")
            aislado(True)
            try:
                c.transfer(handle,c.EXIT)
            except (OSError,Error):
                c.record("esperando_reconexion")
        finally:
            h.close(handle)
        c.wait_for(lambda:c.normal(location))
        aislado()
        with h.opened(0xc0000000) as cable:
            comprobar_cable(cable,destino)
        if log.exists():
            log.rename(log.with_name(datetime.now().strftime("operacion-%Y%m%d-%H%M%S-%f.ok")))
        c.record("verificacion_tras_reinicio",accion=accion)
    finally:
        prevent(0x80000000)

def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("accion",nargs="?",choices=ACCIONES,default="comprobar")
    args = parser.parse_args()
    frase = None
    if args.accion in CONFIRMAR:
        print("Operación física experimental. Riesgo de dejar el mando sin arranque.")
        print("Si autorizas esta operación escribe exactamente",CONFIRMAR[args.accion],flush=True)
        frase = input()
    try:
        iniciar(args.accion,frase)
    except (Error,OSError,KeyboardInterrupt,ValueError,KeyError,EOFError) as e:
        print("Detenido.",str(e),file=sys.stderr)
        if args.accion in CONFIRMAR:
            print("Si está en modo de actualización, no fuerces el reinicio ni desconectes el cable. Revisa el registro.",file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    sys.exit(main())
