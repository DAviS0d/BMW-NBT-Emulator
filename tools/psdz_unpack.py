# © 2026 davisod & JEtsKi
"""Unpack compressed BMW psdzdata flash files (swfl/btld/flsl ...).

The KOMBI F-series files use UCL NRV2B with an 8-bit bit buffer, as consecutive
streams that each end with the NRV end marker and expand to whole flash blocks
(typically 512 KiB or 640 KiB). Verified on the F10/F11 KOMBI (SWFL 3C1..3C4,
413, BTLD 3C0, FLSL 393): decompressed images contain intact VxWorks/MIPS code
and Fujitsu FR code. Blocks that do not compress are stored as 512 KiB of
plain bytes, and a trailing table region may be stored plain (6WB SWFL 16E8).

Usage: py -3 tools/psdz_unpack.py INPUT [OUTPUT.raw]
"""
import sys
from pathlib import Path

class Bits:
    def __init__(s,src,i): s.src=src; s.i=i; s.bb=0
    def bit(s):
        if s.bb & 0x7f: s.bb=(s.bb*2)&0x1ff
        else: s.bb=s.src[s.i]*2+1; s.i+=1
        return (s.bb>>8)&1
    def byte(s):
        v=s.src[s.i]; s.i+=1; return v
def nrv(src, start=0, kind='2b', limit=1<<26):
    b=Bits(src,start); dst=bytearray(); last=1
    try:
        while len(dst)<limit:
            while b.bit(): dst.append(b.byte())
            m_off=1
            if kind=='2b':
                while True:
                    m_off=m_off*2+b.bit()
                    if b.bit(): break
                if m_off==2: m_off=last
                else:
                    m_off=(m_off-3)*256+b.byte()
                    if m_off==0xffffffff or m_off<0 and False: break
                    if m_off==0xffffffff: break
                    m_off+=1; last=m_off
                m_len=b.bit(); m_len=m_len*2+b.bit()
                if m_len==0:
                    m_len=1
                    while True:
                        m_len=m_len*2+b.bit()
                        if b.bit(): break
                    m_len+=2
                m_len+= (m_off>0xd00)
            else:
                while True:
                    m_off=m_off*2+b.bit()
                    if b.bit(): break
                    m_off=(m_off-1)*2+b.bit()
                if m_off==2:
                    m_off=last; m_len=b.bit()
                else:
                    m_off=(m_off-3)*256+b.byte()
                    if m_off==0xffffffff: break
                    m_len=(m_off^0xffffffff)&1; m_off>>=1; m_off+=1; last=m_off
                if kind=='2d':
                    m_len=m_len*2+b.bit()
                    if m_len==0:
                        m_len=1
                        while True:
                            m_len=m_len*2+b.bit()
                            if b.bit(): break
                        m_len+=2
                    m_len+=(m_off>0x500)
                else:  # 2e
                    if m_len: m_len=1+b.bit()
                    elif b.bit(): m_len=3+b.bit()
                    else:
                        m_len=1
                        while True:
                            m_len=m_len*2+b.bit()
                            if b.bit(): break
                        m_len+=3
                    m_len+=(m_off>0x500)
            p=len(dst)-m_off
            if p<0: return dst, b.i, 'bad offset'
            for k in range(m_len+1): dst.append(dst[p+k])
    except IndexError:
        return dst, b.i, 'eof'
    return dst, b.i, 'end'

RAW_BLOCK = 0x80000


def unpack(src):
    """Expand a flash file; returns (data, bytes_consumed, layout).

    Blocks are NRV2B streams; a block that does not compress is stored as
    512 KiB of plain bytes, and a trailing region (tables, pointers) may be
    stored plain. layout: c = compressed block, R = stored block, T = stored tail.
    """
    i, blocks, layout = 0, [], ''
    while i < len(src):
        out, used, why = nrv(src, i, '2b', limit=1 << 24)
        if why == 'end' and out:
            blocks.append(out); i = used; layout += 'c'
            continue
        # Several stored blocks can follow each other (6WB SWFL 16E8 blocks 81 and 82),
        # so a full-size stored block is taken even when the next block is stored too.
        nxt = i + RAW_BLOCK
        if nxt < len(src):
            blocks.append(src[i:nxt]); i = nxt; layout += 'R'
            continue
        blocks.append(src[i:]); i = len(src); layout += 'T'
    return b''.join(blocks), i, layout


if __name__ == '__main__':
    source = Path(sys.argv[1])
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else source.with_name(source.name + '.raw')
    data, used, layout = unpack(source.read_bytes())
    target.write_bytes(data)
    print(f'{source.name}: {source.stat().st_size} -> {len(data)} bytes, blocks {layout} -> {target}')
