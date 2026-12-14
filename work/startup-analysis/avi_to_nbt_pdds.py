"""Prepare a local NBT PDDS candidate from an extracted EVO AVI; never deploys."""
import hashlib,io,json,struct,subprocess,sys
from pathlib import Path
from PIL import Image
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/"encoder-deps"))
import lzokay,pdds
ROOT=HERE.parents[1]
EXTRACT=ROOT/"outputs/NBT_Evo_startup/swfl_0000271a_007_051_002"
SOURCE=EXTRACT/"original/eva_animation_0x09_0x0_0x002_0x00.avi"
TEMPLATE=ROOT/"outputs/NBT_files/00001e6b/Intel/fs/sda0/repository/istep/opt/car/data/eva/images/eva_ani_0x01_10.pdds"
OUT=EXTRACT/"nbt-ready-M-center";OUT.mkdir(exist_ok=False)
probe=json.loads(subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_streams","-of","json",str(SOURCE)],capture_output=True,text=True,check=True).stdout)["streams"][0]
assert (probe["width"],probe["height"],probe["r_frame_rate"])==(1280,480,"25/1")
count=int(probe["nb_frames"]);header=bytearray(TEMPLATE.read_bytes()[:128]);assert header[:4]==b"PDDS" and header[84:88]==b"DXT1"
assert struct.unpack_from("<II",header,12)==(480,1280)
struct.pack_into("<I",header,28,count)
output=OUT/"eva_ani_0x01_10.pdds";hashes=[];previous=None
proc=subprocess.Popen(["ffmpeg","-v","error","-i",str(SOURCE),"-f","rawvideo","-pix_fmt","rgb24","pipe:1"],stdout=subprocess.PIPE)
try:
 with output.open("xb") as target:
  target.write(header)
  for i in range(count):
   raw=proc.stdout.read(1280*480*3)
   if len(raw)!=1280*480*3:raise ValueError("short video frame")
   im=Image.frombytes("RGB",(1280,480),raw);dds=io.BytesIO();im.save(dds,format="DDS",pixel_format="DXT1");payload=dds.getvalue();assert payload[84:88]==b"DXT1"
   blocks=payload[128:];assert len(blocks)==307200
   if previous is None:
    delta=blocks
   else:
    delta=bytearray()
    for at in range(0,len(blocks),8):
     block=blocks[at:at+8]
     if block==previous[at:at+8]:delta.append(0xb7)
     else:delta.append(0);delta.extend(block)
    delta=bytes(delta)
    assert len(delta)!=len(blocks),"ambiguous frame length"
    assert pdds.apply_delta(previous,delta,320,120)==blocks
   encoded=lzokay.compress(delta)
   assert pdds.lzo1x(encoded)==delta
   previous=blocks
   hashes.append(hashlib.sha256(blocks).hexdigest());target.write(b"HEAD"+struct.pack("<I",len(encoded))+encoded)
   if i%25==0:print("encoded",i,flush=True)
  assert not proc.stdout.read(1)
 assert proc.wait()==0
finally:
 proc.stdout.close()
 if proc.poll() is None:proc.kill();proc.wait()
verified=[]
for i,blocks in pdds.frames(output):
 verified.append(hashlib.sha256(blocks).hexdigest())
 if i in (0,25,50,75,100,125,149):
  Image.open(io.BytesIO(b"DDS "+header[4:]+blocks)).convert("RGB").save(OUT/f"verified_frame_{i:03d}.png")
assert verified==hashes and len(verified)==count
im.save(OUT/"eva_splash_0x01_10.png")
report={"source":str(SOURCE),"source_sha256":hashlib.sha256(SOURCE.read_bytes()).hexdigest(),"width":1280,"height":480,"fps":25,"frames":count,"duration_seconds":float(probe["duration"]),"candidate_bytes":output.stat().st_size,"original_nbt_bytes":TEMPLATE.stat().st_size,"candidate_sha256":hashlib.sha256(output.read_bytes()).hexdigest(),"verification":f"All {count} DXT1 frames independently decompressed, deltas reconstructed, and matched SHA256; native hardware playback not yet tested","native_nbt_modified":False,"encoding":f"DXT1, first keyframe then {count-1} temporal block deltas, LZO1X HEAD chunks; NBT header template"}
(OUT/"validation.json").write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
