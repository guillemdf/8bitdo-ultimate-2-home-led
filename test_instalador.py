"""Ensayos sin acceso a interfaces físicas. Las tramas terminan en SimBoot."""
import sys
import unittest
import tempfile
from pathlib import Path
from contextlib import ExitStack, nullcontext
from unittest.mock import patch
import instalador as i
import operacion_led as m
import selectivo as s

import os
import firmware as fw

class SimBoot:
    def __init__(self,original,identity):
        self.f = bytearray(original)
        self.identity = identity
        self.fail_after = None
        self.ops = []

    def xfer(self,q):
        cmd = q[1]
        addr = int.from_bytes(q[13:17],"little")
        n = int.from_bytes(q[5:7],"little")
        r = bytearray(64)
        r[1],r[4] = 5,cmd
        r[14:18] = q[13:17]
        if cmd==8:
            r[6] = 2
            r[18:20] = self.identity.to_bytes(2,"little")
        elif cmd==5:
            r[6] = n
            r[18:18+n] = self.f[addr:addr+n]
        else:
            if len(self.ops)==self.fail_after:
                return None
            if cmd==4:
                self.f[addr:addr+4096] = b"\xff"*4096
                self.ops.append(("erase",addr,addr+4096))
            elif cmd==3:
                data = q[17:17+n]
                if any((x&y)!=y for x,y in zip(self.f[addr:addr+n],data)):
                    raise AssertionError("Escritura sin borrado")
                self.f[addr:addr+n] = data
                self.ops.append(("write",addr,addr+n))
            else:
                raise AssertionError(cmd)
        return bytes(r)

@unittest.skipUnless(os.getenv("U2W_DAT"),"Requiere U2W_DAT")
class Motor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.SimBoot = SimBoot
        raw = bytearray(b"\xff"*fw.TOTAL)
        raw[:fw.BASE] = b"T"*fw.BASE
        raw[fw.BASE:fw.BASE+fw.SIZE] = fw.stock()
        raw[0x32000:0x56000] = raw[fw.BASE:fw.END]
        raw[0x7e000:0x7e002] = bytes((4,0))
        cls.original = bytes(raw)
        mock_boot = patch.object(fw,"BOOT_REF",fw.digest(raw[:fw.BASE]))
        mock_boot.start()
        cls.addClassCleanup(mock_boot.stop)
        cls.lab = s.Laboratorio(cls.original,directo=True)

    def test_simulacion(self):
        self.assertEqual(self.lab.ensayo()["recuperacion_exacta_bytes"],fw.TOTAL)

    def setUp(self):
        self.sim = self.SimBoot(self.original,identity=0x6012)
        self.log = []

    def xfer(self,q):
        self.assertEqual(len(q),65)
        self.assertEqual(q[:2],b"\0\x05")
        self.assertIn(q[2],(8,5,4,3))
        r = self.sim.xfer(q[1:])
        if r is None:
            raise TimeoutError("Corte simulado")
        return b"\0"+r

    def ejecutar(self,restaurar=False,canal=None):
        return m.ejecutar(canal or self.xfer,self.original,restaurar,lambda:None,self.log.append)

    def test_ambos_sentidos_con_protocolo(self):
        for vuelta,expected in [(False,self.lab.candidato),(True,self.original)]:
            self.log.clear()
            self.sim.ops.clear()
            self.assertEqual(self.ejecutar(vuelta),expected)
            self.assertEqual(self.sim.f,expected)
            self.assertEqual(len(self.sim.ops),196)
            self.assertEqual(self.sim.ops[-1],("write",s.SUMA,s.SUMA+4))
            self.assertEqual(self.log,["lectura_previa","inicio_sectores","previo_suma","flash_verificada"])
            self.assertEqual([x[1] for x in self.sim.ops if x[0]=="erase"],[s.CONTROL,s.LED])

    def test_sin_autorizacion(self):
        with patch.object(i.h,"open_file",side_effect=AssertionError("Acceso físico")):
            for a in ("instalar","restaurar"):
                with self.assertRaisesRegex(s.Error,"autorización"):
                    i.iniciar(a)
                with self.assertRaises(s.Error):
                    i.iniciar(a,"sí")

    def test_receptor_en_espera(self):
        with patch.object(i.h,"inventory",return_value=[dict(id=r"USB\VID_2DC8&PID_6013")]):
            with self.assertRaisesRegex(s.Error,"receptor"):
                i.aislado()

    def test_modelo_ajeno(self):
        self.sim.identity=0x301b
        with self.assertRaises(s.Error):
            self.ejecutar()
        self.assertFalse(self.sim.ops)

    def test_estado_no_admitido(self):
        for offset in (0x1234,0x31018,0x32000,0x7c000,0x7e000,0xf500):
            copy = bytearray(self.original)
            copy[offset]^=1
            with self.assertRaises(s.Error):
                m.previo(self.lab,bytes(copy),False)
            with self.assertRaises(s.Error):
                m.previo(self.lab,bytes(copy),True)

    def test_corte_y_recuperacion(self):
        self.sim.fail_after=41
        with self.assertRaises(TimeoutError):
            self.ejecutar()
        self.assertEqual(len(self.sim.ops),41)
        self.assertEqual(self.sim.f[s.SUMA:s.SUMA+4],b"\xff"*4)
        self.sim.fail_after=None
        self.assertEqual(self.ejecutar(True),self.original)

    def test_error_respuesta_borrado(self):
        def fallo(frame):
            r=self.xfer(frame)
            if frame[2]==4:
                return r[:3]+b"\x01"+r[4:]
            return r
        with self.assertRaises(s.Error):
            self.ejecutar(canal=fallo)
        self.assertEqual(len(self.sim.ops),1)
        self.assertNotIn("previo_suma",self.log)

    def test_corrupcion_tras_verificar_bloque(self):
        def fallo(frame):
            r=self.xfer(frame)
            if len(self.sim.ops)==170 and frame[2]==3:
                self.sim.f[s.LED]^=1
            return r
        with self.assertRaisesRegex(s.Error,"previa"):
            self.ejecutar(canal=fallo)
        self.assertNotIn("previo_suma",self.log)
        self.assertEqual(len(self.sim.ops),195)

    def test_datos_privados_al_restaurar(self):
        self.sim.f[:]=self.lab.candidato
        self.sim.f[0x74000]^=1
        resultado = self.ejecutar(True)
        self.assertEqual(resultado[:s.END],self.original[:s.END])
        self.assertNotEqual(resultado[0x74000],self.original[0x74000])

    def test_controlador_windows_ficticio(self):
        # Ninguna función USB de Windows es accesible durante este ensayo.
        with ExitStack() as stack:
            folder=Path(stack.enter_context(tempfile.TemporaryDirectory()))
            def sustituir(obj,key,**kwargs):
                return stack.enter_context(patch.object(obj,key,**kwargs))
            sustituir(i.c,"LOG",new=folder/"registro")
            sustituir(i.c,"record")
            sustituir(i,"copias",return_value=self.original)
            sustituir(i.privado,"folder",return_value=folder)
            sustituir(i.h,"open_file",side_effect=AssertionError("USB físico"))
            sustituir(i.h,"api",return_value=lambda n:1)
            sustituir(i.h,"inventory",return_value=[])
            sustituir(i.h,"opened",side_effect=lambda access:nullcontext("app"))
            sustituir(i,"aislado",return_value="test")
            sustituir(i,"arranque",return_value="boot")
            sustituir(i.h,"close")
            sustituir(i.c,"normal")
            def comprobar(handle,mem):
                self.assertEqual(handle,"app")
                self.assertEqual(self.sim.f,mem)
            sustituir(i,"comprobar_cable",side_effect=comprobar)
            cambios=sustituir(i.c,"transfer")
            pending=[]
            def io(handle,frame,n,**kw):
                self.assertEqual(handle,"boot")
                if frame is None:
                    return pending.pop()
                pending.append(self.xfer(frame))
            sustituir(i.c,"_io",new=io)
            for accion in ("instalar","restaurar"):
                cambios.reset_mock()
                i.iniciar(accion,i.CONFIRMAR[accion])
                self.assertEqual([x.args[1] for x in cambios.call_args_list],[i.c.ENTER,i.c.EXIT])
            self.assertEqual(self.sim.f,self.original)
            self.sim.fail_after=len(self.sim.ops)+8
            cambios.reset_mock()
            with self.assertRaises(TimeoutError):
                i.iniciar("instalar",i.CONFIRMAR["instalar"])
            self.assertEqual([x.args[1] for x in cambios.call_args_list],[i.c.ENTER])
            self.assertTrue((folder/"operacion-led.pendiente").exists())
