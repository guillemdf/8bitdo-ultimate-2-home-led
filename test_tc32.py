"""Intérprete de prueba del subconjunto TC32 emitido. RAM, registros periféricos y GPIO simulados."""
import struct
import unittest

import led_offline as led
from firmware import stock, BASE

ENABLE = 0x800780
COMPARE = 0x8007a8
OEN = 0x80058a
RETURN = 0x3344

class CPU:
    def __init__(self, app):
        self.app = app
        self.r = [0]*16
        self.r[14] = RETURN
        self.stack = []
        self.mem = {ENABLE:0x0e,OEN:0xff}
        self.mux = []
        self.eq = False
        self.trace = []

    def at(self,pc):
        return struct.unpack_from("<H",self.app,pc-BASE)[0]

    def run(self,pc,stops=(RETURN,0xf5ce,0xf5ee)):
        for _ in range(160):
            if pc in stops:
                return pc
            self.trace.append(pc)
            r = self.r
            if pc==0x129cc:  # función de multiplexado de fábrica, tratada como caja negra
                self.mux.append(tuple(r[:2]))
                r[:4] = [0xbad]*4
                pc = r[14]
                continue
            w = self.at(pc)
            d,s = w&7,(w>>3)&7
            imm,reg = w&255,(w>>8)&7
            following = pc+2
            if 0x9000<=w<0x9800:
                lo = self.at(pc+2)
                if lo>>11!=19:
                    raise AssertionError("TJL incompleto")
                delta = ((w&2047)<<11)|(lo&2047)
                if delta & (1<<21):
                    delta -= 1<<22
                r[14] = pc+4
                following = r[14]+2*delta
            elif 0x0800<=w<0x1000:
                literal = ((pc+4)&~3)+4*imm
                r[reg] = struct.unpack_from("<I",self.app,literal-BASE)[0]
            elif 0xa000<=w<0xa800:
                r[reg] = imm
            elif 0xa800<=w<0xb000:
                self.eq = r[reg]==imm
                self.carry = r[reg]>=imm
            elif 0xb000<=w<0xc000:
                r[reg] = (r[reg]+(-imm if w&2048 else imm))&0xffffffff
                self.eq = r[reg]==0
            elif 0xec00<=w<0xec40:
                r[d] = r[s]
            elif 0xe800<=w<0xea00:
                r[d] = (r[s]+r[(w>>6)&7])&0xffffffff
            elif 0x0240<=w<0x0280:
                self.carry = r[s]==0
                r[d] = -r[s]&0xffffffff
            elif 0<=w<0x0040:
                r[d] &= r[s]
            elif 0x0140<=w<0x0180:
                r[d] = (r[d]+r[s]+self.carry)&0xffffffff
            elif 0x0280<=w<0x02c0:
                self.eq = r[d]==r[s]
                self.carry = r[d]>=r[s]
            elif 0xc300<=w<0xc400:
                if not self.carry:
                    following = pc+4+2*(imm if imm<128 else imm-256)
            elif 0xc000<=w<0xc200:
                if self.eq==(w<0xc100):
                    following = pc+4+2*(imm if imm<128 else imm-256)
            elif 0x8000<=w<0x8800:
                following = pc+4+2*((w&2047)-(2048 if w&1024 else 0))
            elif 0x6500<=w<0x6600:
                self.stack.append(r[14])
                for i in reversed(range(8)):
                    if imm & (1<<i):
                        self.stack.append(r[i])
            elif 0x6d00<=w<0x6e00:
                for i in range(8):
                    if imm & (1<<i):
                        r[i] = self.stack.pop()
                following = self.stack.pop()
            elif w==0x6c08:
                r[3] = self.stack.pop()
            elif w==0x6c0f:
                for i in range(4):
                    r[i] = self.stack.pop()
            elif 0x0600<=w<0x0700:
                r[d+((w>>4)&8)] = r[(w>>3)&15]
            elif 0x0700<=w<0x0780:
                following = r[(w>>3)&15]&~1
            elif 0xf000<=w<0xf800:
                r[d] = (r[s]<<((w>>6)&31))&0xffffffff
            elif 0xf800<=w:
                r[d] = r[s]>>((w>>6)&31)
            elif 0x0300<=w<0x0340:
                r[d] |= r[s]
            elif 0x0380<=w<0x03c0:
                r[d] &= ~r[s]
            elif 0x4800<=w<0x4840:
                r[d] = self.mem[r[s]]&255
            elif 0x4000<=w<0x4040:
                self.mem[r[s]] = r[d]&255
            elif 0x5000<=w<0x5040:
                self.mem[r[s]] = r[d]
            else:
                raise AssertionError(f"Operación inesperada {w:#06x} en {pc:#x}")
            pc = following
        raise AssertionError("Bucle sin retorno")

import os
@unittest.skipUnless(os.getenv("U2W_DAT"),"Requiere U2W_DAT")
class Rutas(unittest.TestCase):
    def test_tjl_de_fabrica(self):
        for pc,dest in ((0xf70e,0x129cc),(0x10bce,0x10820),(0xf5bc,0xf4d8)):
            self.assertEqual(led.call(pc,dest),stock()[pc-BASE:pc-BASE+4])

    def test_inicio_y_luces(self):
        for level in led.LEVELS[1:]:
            app = led.model(stock(),level)
            duty = int(level.split()[0])*100
            cpu = CPU(app)
            cpu.stack = [RETURN]
            cpu.r[3],cpu.r[1] = ENABLE,cpu.mem[ENABLE]
            self.assertEqual(cpu.run(0xf71c),RETURN)
            self.assertEqual(cpu.mem,{ENABLE:0x3e,OEN:0xdf,COMPARE:10000<<16})
            self.assertEqual(cpu.stack,[])
            self.assertEqual(cpu.mux,[(0x120,25)])
            for pc,on in [(0xf566,True),(0xf54a,False),(0xf5ea,True),(0xf5ca,False)]:
                with self.subTest(nivel=level,origen=hex(pc)):
                    cpu = CPU(app)
                    cpu.r[3] = 0x120
                    if pc>=0xf5ca:
                        cpu.stack.append(RETURN)
                    self.assertEqual(cpu.run(pc),RETURN)
                    self.assertEqual(cpu.stack,[])
                    self.assertEqual(cpu.mem[COMPARE],(10000<<16)+(duty if on else 0))
                    self.assertEqual(set(cpu.mem),{ENABLE,OEN,COMPARE})
                    if pc<0xf5ca:
                        self.assertIn(0xf506,cpu.trace)
                        self.assertEqual(cpu.r[14],RETURN)

    def test_otros_pines(self):
        for pin in (0x110,0x310):
            for pc,reg in ((0xf5ca,1),(0xf5ea,2)):
                cpu = CPU(led.model(stock(),"1 %"))
                cpu.r[3] = pin
                self.assertEqual(cpu.run(pc),pc+4)
                self.assertEqual(cpu.r[reg],pin)
                self.assertEqual(cpu.r[3],pin<<16)
                self.assertNotIn(COMPARE,cpu.mem)
                self.assertEqual(cpu.stack,[])
