"""Registro local de una unidad con USB directo. Solo consultas de lectura."""
import json
import os
import ciclo_autorizado as c
import lectura_manual as manual
import privado
import firmware as fw
import hid_windows as h
from selectivo import Laboratorio, validar
from protocolo import Error

def registro():
    return privado.folder() / "unidad.dpapi"

def registrar_unidad():
    validar(not registro().exists(),"Ya existe un registro. No se sobrescribirá.")
    validar(not h.ids(),"Desconecta primero TODOS los dispositivos 8BitDo, incluida la base.")
    print("Conecta solo el mando Clear Blue por cable USB directo en XInput.")
    validar(input("Sin receptor ni base. Escribe SOLO CABLE para leer: ")=="SOLO CABLE","Cancelado")
    roots = [x.upper() for x in h.ids() if x.upper().startswith("USB\\")
             and "&MI_" not in x.upper() and "&IG_" not in x.upper()]
    validar(len(roots)==1 and roots[0].rsplit("\\",1)[0]==h.ROOT,"USB ambiguo o incompatible")
    h.CABLE = fw.digest(roots[0].encode())
    h.require_target(h.inventory())
    location = c.port(h.ROOT)
    manual.PORT_HASH = fw.digest(location.encode())
    input("Desenchufa el cable SOLO del lado del mando y pulsa Intro: ")
    validar(not h.ids(),"Sigue conectado un dispositivo 8BitDo")
    input("Reconecta el mismo mando al mismo cable, espera unos segundos y pulsa Intro: ")
    c.normal(location)
    with h.consultas() as ask:
        raw,info = fw.double_read(ask)
    c.normal(location)
    validar(info["identificacion"]["edicion"]==4 and info["comparacion_dat"],"Se requiere edición 4 original")
    Laboratorio(raw,directo=True)
    names = [privado.save(raw).name for _ in range(2)]
    meta = dict(cable=h.CABLE,port=manual.PORT_HASH,files=names,sha=fw.digest(raw))
    secure = privado.transform(json.dumps(meta).encode(),True)
    with registro().open("xb") as file:
        file.write(secure)
        file.flush()
        os.fsync(file.fileno())
    validar(copias()==raw,"No se pudo verificar el registro")
    print("Registro y dos copias verificados. / Two local backups verified.")

def copias():
    if not registro().is_file():
        raise Error("Falta el registro local. Consulta README.md antes de ejecutar copia.")
    meta = json.loads(privado.transform(registro().read_bytes(),False))
    names = meta["files"]
    validar(len(names)==2 and len(set(names))==2,"Registro incompleto")
    for name in names:
        path = privado.folder()/name
        validar(path.name==name and name.startswith("U2W-"),"Ruta de copia inesperada")
        raw = privado.recover(path)
        validar(fw.digest(raw)==meta["sha"],"La copia no coincide con el registro")
    h.CABLE = meta["cable"]
    manual.PORT_HASH = meta["port"]
    return raw
