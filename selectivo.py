"""Instalación y recuperación simuladas en RAM. Sin transporte, puertos ni salida binaria."""
import json
import struct
import sys
import zlib
from pathlib import Path
from dataclasses import dataclass

import firmware as fw
from espejo import variante
from protocolo import BASE, END, SIZE, TOTAL, Error

HASH_VARIANTE = "8522b67f1a800ba977b1f5363614211a9095de0c445f2c6a644c9dfa2e54a4a6"
HASH_DIRECTO = "4f6dba7b224906802b6cf1f4c0c1b5434244158b5cd59e42531803e5737e508b"
CONTROL, LED, SUMA = 0x1c000, 0xf000, 0x1ca64
SECTOR, PAGINA = 4096, 256
VACIO = b"\xff"*SECTOR

def validar(ok, motivo):
    if not ok:
        raise Error(motivo)

@dataclass(frozen=True)
class Paso:
    direccion: int
    datos: bytes | None  # None representa un borrado simulado de sector completo

    def aplicar(self, memoria):
        i = self.direccion
        validar(type(memoria) is bytearray and len(memoria)==TOTAL,"Memoria ficticia incorrecta")
        validar(i//SECTOR*SECTOR in (CONTROL,LED),"Sector prohibido")
        if self.datos is None:
            validar(i in (CONTROL,LED),"Borrado sin alinear")
            memoria[i:i+SECTOR] = VACIO
            return
        n = len(self.datos)
        validar(0<n<=46 and i//PAGINA==(i+n-1)//PAGINA,"Bloque fuera de página")
        validar(i+n<=SUMA or i>=SUMA+4 or (i==SUMA and n==4),"Cruce de la suma")
        validar(memoria[i:i+n]==VACIO[:n],"Bloque ya programado")
        for j,b in enumerate(self.datos):
            memoria[i+j] &= b
        validar(memoria[i:i+n]==self.datos,"Fallo de lectura simulada")

def pasos(destino):
    yield Paso(CONTROL,None)
    yield Paso(LED,None)
    for i,fin in ((LED,LED+SECTOR),(CONTROL,SUMA),(SUMA+4,CONTROL+SECTOR)):
        while i<fin:
            j = min(i+46,fin,(i//PAGINA+1)*PAGINA)
            data = destino[i:j]
            if data!=VACIO[:len(data)]:
                yield Paso(i,data)
            i = j
    yield Paso(SUMA,destino[SUMA:SUMA+4])

def regiones(mem):
    return bytes(mem[LED:LED+SECTOR]+mem[CONTROL:CONTROL+SECTOR])

def confirmar(mem,destino):
    validar(len(mem)==TOTAL and mem==destino,"La flash reconstruida difiere")
    area = mem[BASE:SUMA-4]
    validar(struct.unpack_from("<II",mem,SUMA-4)==(zlib.crc32(area)^0xffffffff,sum(area)),
            "CRC o suma incorrectos")
    validar(fw.digest(mem[BASE:BASE+SIZE]) in (HASH_DIRECTO,HASH_VARIANTE,fw.REF[110][1]),"SHA-256 inesperado")

class Laboratorio:
    def __init__(self,original,*,directo=False):
        validar(type(original) is bytes and len(original)==TOTAL,"Copia truncada")
        report = fw.inspect_dump(original)
        validar(not report["actualizacion_pendiente"],"Actualización pendiente")
        validar(report["boot_referencia"] and report["cola_ff"] and original[BASE:END]==original[0x32000:0x56000],
                "Arranque, banco B o relleno inesperados")
        validar(report["firmware"]=="1.10","Solo V1.10")
        validar(original[0x7e000:0x7e002]==bytes((4,0)),"Edición de memoria desconocida")
        app = original[BASE:BASE+SIZE]
        if directo:
            from directo import candidato
            mod = candidato(app)
            self.hash = HASH_DIRECTO
        else:
            mod = variante(app)
            self.hash = HASH_VARIANTE
        validar(fw.digest(mod)==self.hash,"Variante desconocida")
        self.original = original
        self.candidato = original[:BASE]+mod+original[BASE+SIZE:]
        validar({i//SECTOR*SECTOR for i,(a,b) in enumerate(zip(original,self.candidato)) if a!=b}
                =={LED,CONTROL},"Cambios fuera de los dos sectores")
        self.ida = tuple(pasos(self.candidato))
        self.vuelta = tuple(pasos(original))
        self.estados = set()
        for inicio,plan in ((original,self.ida),(self.candidato,self.vuelta)):
            m = bytearray(inicio)
            for op in plan[:-1]:
                op.aplicar(m)
                self.estados.add(regiones(m))

    def ejecutar(self,actual,restaurar=False,corte=None):
        validar(type(actual) is bytes and len(actual)==TOTAL,"Entrada incompleta")
        destino,plan = (self.original,self.vuelta) if restaurar else (self.candidato,self.ida)
        if actual==destino:
            return actual
        if restaurar and actual!=self.candidato:
            validar(actual[:LED]==destino[:LED] and actual[LED+SECTOR:CONTROL]==destino[LED+SECTOR:CONTROL]
                    and actual[CONTROL+SECTOR:]==destino[CONTROL+SECTOR:] and regiones(actual) in self.estados,
                    "Estado ajeno al ensayo, recuperación bloqueada")
        elif not restaurar:
            validar(actual==self.original,"Solo se admite el original para instalar")
        validar(corte is None or 0<=corte<=len(plan),"Corte inválido")
        memoria = bytearray(actual)
        for k,op in enumerate(plan):
            if k==corte:
                return bytes(memoria)
            if op.direccion==SUMA:
                validar(memoria[SUMA:SUMA+4]==b"\xff"*4 and memoria[:SUMA]==destino[:SUMA]
                        and memoria[SUMA+4:]==destino[SUMA+4:],"Verificación previa fallida")
            op.aplicar(memoria)
        confirmar(memoria,destino)
        return bytes(memoria)

    def ensayo(self):
        detalle = {}
        for nombre,inicio,plan,restaurar in (("instalar",self.original,self.ida,False),
                                              ("restaurar",self.candidato,self.vuelta,True)):
            for k in range(len(plan)+1):
                intermedio = self.ejecutar(inicio,restaurar,k)
                if 0<k<len(plan):
                    validar(intermedio[SUMA:SUMA+4]==b"\xff"*4,"Suma prematura")
                validar(self.ejecutar(intermedio,True)==self.original,"Recuperación incorrecta")
            detalle[nombre] = dict(borrados=sum(op.datos is None for op in plan),
                                    bloques=sum(op.datos is not None for op in plan),
                                    bytes_programados=sum(len(op.datos or b"") for op in plan),
                                    puntos_comprobados=len(plan)+1,
                                    ultimo_bloque=hex(plan[-1].direccion))
        return dict(modo="Solo RAM",sectores=[hex(CONTROL),hex(LED)],operaciones=detalle,
                    recuperacion_exacta_bytes=TOTAL,sha256_aplicacion_simulada=self.hash,
                    sha256_aplicacion_restaurada=fw.REF[110][1])
