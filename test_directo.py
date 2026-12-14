import unittest
import struct
import zlib
from test_espejo import prepare,direct,COUNT,GATE,PB,COMPARE,RETURN
from firmware import stock,BASE,digest
from directo import candidato


import os
@unittest.skipUnless(os.getenv("U2W_DAT"),"Requiere U2W_DAT")
class Directo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orig = stock()
        cls.new = candidato(cls.orig)

    def test_accesos_directos(self):
        for start in (0xee7c,0xfc68,0xf77a,0xf7c4):
            for port in range(256):
                r = prepare(self.orig,port)
                same = prepare(self.orig,port^32)
                c = prepare(self.new,port^32)
                direct(r,start)
                direct(same,start)
                direct(c,start)
                self.assertEqual(c.stack,same.stack)
                self.assertEqual(c.r[:14],same.r[:14])
                self.assertEqual(c.mem[COMPARE],(10000<<16)+(100 if r.mem[PB]&32 else 0))
                self.assertEqual(c.mem[PB],r.mem[PB])

    def test_lectura_invertida(self):
        for gate in (0,1):
            for port in range(256):
                r = prepare(self.orig,port)
                c = prepare(self.new,port)
                for mode in [1,0]+[2]*12+[3]*8+[0,1]:
                    c.mem[PB] = r.mem[PB]^32
                    for cpu in (r,c):
                        cpu.mem[GATE]=gate
                        cpu.r[:3]=[mode,0x120,COUNT]
                        cpu.r[14]=RETURN
                        cpu.run(0xf590,(RETURN,))
                        self.assertFalse(cpu.stack)
                    self.assertEqual(c.mem[COMPARE],(10000<<16)+(100 if r.mem[PB]&32 else 0))

    def test_regiones(self):
        self.assertEqual(digest(self.new),"4f6dba7b224906802b6cf1f4c0c1b5434244158b5cd59e42531803e5737e508b")
        diff=[BASE+i for i,(a,b) in enumerate(zip(self.orig,self.new)) if a!=b]
        self.assertEqual({i&~4095 for i in diff},{0xf000,0x1c000})
        self.assertEqual(len(diff),259)
        body=self.new[:0x17a60]
        self.assertEqual(struct.unpack_from("<II",self.new,len(body)),
                         (zlib.crc32(body)^0xffffffff,sum(body)))
