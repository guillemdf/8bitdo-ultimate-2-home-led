"""Comparación diferencial de V1.10, adaptación del PR y alternativa al 1 %."""
import struct
import unittest
import zlib

import espejo
from firmware import stock, BASE, Error
from led_offline import model
from test_tc32 import CPU, RETURN, COMPARE, ENABLE, OEN

PB = 0x80058b
GATE = 0x846034
COUNT = 0x846008
PHASE = 0x846004

def prepare(app,port):
    c = CPU(app)
    c.r[:4] = [41,42,43,44]
    c.mem.update({PB:port,0x800588:0x80,GATE:1,COUNT:0,PHASE:0,
                  COMPARE:(10000<<16)+(100 if port&32 else 0)})
    return c

def direct(c,start):
    end = {0xee7c:0xee86,0xfc68:0xfc82,0xf77a:0xf784,0xf7c4:0xf7d2}[start]
    c.mem[PB+16] = 0xff
    c.run(start,(end,))
    if start in (0xee7c,0xfc68):
        first,second = struct.unpack_from("<HH",c.app,end-BASE)
        delta = ((first&2047)<<11)|(second&2047)
        if delta&(1<<21):
            delta -= 1<<22
        if (first>>11,second>>11,end+4+2*delta)!=(18,19,0xfba8):
            raise AssertionError("Destino distinto del esperado")
        c.r[14] = end+4
        c.run(0xfba8,(0xfbae,))

import os
@unittest.skipUnless(os.getenv("U2W_DAT"),"Requiere U2W_DAT")
class Diferencial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orig = stock()
        cls.pr = model(cls.orig,"1 %")
        cls.alt = espejo.variante(cls.orig)

    def test_cuatro_accesos_directos(self):
        for start in (0xee7c,0xfc68,0xf77a,0xf7c4):
            fallos = 0
            for port in range(256):
                ref,pr,alt = [prepare(x,port) for x in (self.orig,self.pr,self.alt)]
                for c in (ref,pr,alt):
                    direct(c,start)
                goal = (10000<<16)+(100 if ref.mem[PB]&32 else 0)
                fallos += pr.mem[COMPARE]!=goal
                self.assertEqual(alt.mem,{**ref.mem,COMPARE:goal})
                self.assertEqual(alt.r[:14],ref.r[:14])
                self.assertEqual(alt.stack,ref.stack)
            self.assertEqual(fallos,128)

    def test_modos_completos(self):
        for gate in (0,1):
            for port in range(256):
                ref,alt = [prepare(x,port) for x in (self.orig,self.alt)]
                for mode in [1,0]+[2]*12+[3]*8+[0,1]:
                    for c in (ref,alt):
                        c.mem[GATE] = gate
                        c.r[:3] = [mode,0x120,COUNT]
                        c.r[14] = RETURN
                        c.run(0xf590,(RETURN,))
                        c.run(0xf734,(0xf73a,))
                        c.stack.pop()
                        self.assertFalse(c.stack)
                    goal = (10000<<16)+(100 if ref.mem[PB]&32 else 0)
                    self.assertEqual(alt.mem,{**ref.mem,COMPARE:goal})
                    self.assertEqual(alt.r[:14],ref.r[:14])

    def test_inicializacion(self):
        for state in range(256):
            c = prepare(self.alt,0)
            c.stack = [RETURN]
            c.r[3],c.r[1] = ENABLE,state
            c.mem[ENABLE],c.mem[OEN] = state,state
            c.run(0xf71c,(RETURN,))
            self.assertEqual(c.mux,[(0x120,25)])
            self.assertEqual(c.mem[ENABLE],state|0x30)
            self.assertEqual(c.mem[OEN],state&~32)
            self.assertEqual(c.mem[COMPARE],10000<<16)
            self.assertFalse(c.stack)

    def test_integridad(self):
        with self.assertRaises(Error):
            espejo.variante(self.orig[:-1])
        with self.assertRaises(Error):
            espejo.variante(self.pr)
        allowed = [(0xf71c,10),(0xf736,4),(0xf780,4),(0xf7ce,4),(0xfbaa,4),
                   (0x1c990,152),(0x1ca60,8)]
        self.assertEqual(len(self.alt),len(self.orig))
        for i,(before,after) in enumerate(zip(self.orig,self.alt)):
            if before!=after:
                self.assertTrue(any(x<=i+BASE<x+n for x,n in allowed))
        body = self.alt[:0x17a60]
        self.assertEqual(struct.unpack_from("<II",self.alt,len(body)),
                         (zlib.crc32(body)^0xffffffff,sum(body)))
