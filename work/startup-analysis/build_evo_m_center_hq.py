"""Build an HQ BC1 NBT candidate with the central M held through the handoff."""
import sys,hashlib,struct,json
from pathlib import Path
from PIL import Image
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE/"encoder-deps"));import lzokay,pdds
ROOT=HERE.parents[1];BASE=ROOT/"outputs/NBT_Evo_startup/swfl_0000271a_007_051_002";Q=BASE/"quality-work"
OUT=BASE/"nbt-ready-M-center-HQ-hold";OUT.mkdir(exist_ok=False)
header=bytearray((BASE/"unit-backup-and-verification/backup-eva_ani_0x01_10.pdds").read_bytes()[:128]);struct.pack_into("<I",header,28,250)
last=None;hashes=[];path=OUT/"eva_ani_0x01_10.pdds"
with path.open("xb") as out:
 out.write(header)
 for i in range(250):
  source_index=min(i+1,125);data=(Q/"bc1-best"/f"frame_{source_index:03d}.dds").read_bytes();assert data[:4]==b"DDS " and data[84:88]==b"DXT1";blocks=data[128:];assert len(blocks)==307200
  if last is None:delta=blocks
  else:
   delta=bytearray()
   for at in range(0,len(blocks),8):
    b=blocks[at:at+8]
    if b==last[at:at+8]:delta.append(0xb7)
    else:delta.append(0);delta.extend(b)
   delta=bytes(delta);assert len(delta)!=len(blocks);assert pdds.apply_delta(last,delta,320,120)==blocks
  compressed=lzokay.compress(delta);assert pdds.lzo1x(compressed)==delta
  out.write(b"HEAD"+struct.pack("<I",len(compressed))+compressed);last=blocks;hashes.append(hashlib.sha256(blocks).hexdigest())
verified=[hashlib.sha256(b).hexdigest() for _,b in pdds.frames(path)];assert verified==hashes and len(verified)==250
Image.open(Q/"source/frame_125.png").convert("RGB").save(OUT/"eva_splash_0x01_10.png")
report={"source_animation":"eva_animation_0x09_0x0_0x002_0x00.avi","source_swfl":"0000271a 007_051_002","width":1280,"height":480,"frames":250,"fps":25,"animation_seconds":10,"motion_seconds":5,"hold_seconds":5,"final_splash":"Central M retained until native HMI handoff","encoder":"DirectXTex texconv may2026 BC1_UNORM uniform-weighted dither","compression_sample_comparison":json.loads((Q/"sample-quality.json").read_text()),"verification":"All 250 DXT1 frames reconstructed and SHA256 matched; final 125 frames identical; local only, hardware not yet tested","native_installed":False,"files":{}}
for f in (path,OUT/"eva_splash_0x01_10.png"):report["files"][f.name]={"bytes":f.stat().st_size,"sha256":hashlib.sha256(f.read_bytes()).hexdigest()}
(OUT/"validation.json").write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
