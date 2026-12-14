"""No se abre ningún dispositivo. La carpeta de copias es temporal."""
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch
import unidad as u
import instalador as i

class Registro(unittest.TestCase):
    def test_sin_permiso(self):
        for op in i.CONFIRMAR:
            with self.assertRaisesRegex(i.Error,"autorización"):
                i.iniciar(op,"sí")

    def test_receptor(self):
        with patch.object(u.h,"ids",return_value=["USB\\VID_2DC8&PID_6013"]), \
             patch.object(u,"registro",return_value=Path("ausente")):
            with self.assertRaisesRegex(i.Error,"Desconecta"):
                u.registrar_unidad()

    def test_registro(self):
        raw = bytes(u.fw.TOTAL)
        info = dict(identificacion=dict(edicion=4),comparacion_dat=True)
        device = u.h.ROOT+"\\TEST"
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(u.privado,"folder",return_value=Path(tmp)), \
             patch.object(u.h,"CABLE",None), patch.object(u.manual,"PORT_HASH",None), \
             patch.object(u.h,"ids",side_effect=[[],[device],[]]), \
             patch.object(u.h,"inventory",return_value=[]), patch.object(u.h,"require_target"), \
             patch.object(u.c,"port",return_value="test"), patch.object(u.c,"normal"), \
             patch.object(u.h,"consultas",return_value=nullcontext(None)), \
             patch.object(u.fw,"double_read",return_value=(raw,info)), patch.object(u,"Laboratorio"), \
             patch("builtins.input",return_value="SOLO CABLE"):
            u.registrar_unidad()
            self.assertEqual(u.copias(),raw)
            self.assertEqual(u.h.conexion(device),"cable")
            self.assertNotEqual(u.h.conexion(device+"X"),"cable")
            with self.assertRaises(i.Error):
                u.registrar_unidad()
            next(Path(tmp).glob("U2W-*.dpapi")).write_bytes(b"corrupt")
            with self.assertRaises(i.Error):
                u.copias()
