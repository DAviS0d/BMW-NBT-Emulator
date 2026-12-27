import hashlib,importlib.util,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
parser=Path(r"C:\Users\david\Documents\Codex\2026-10-24\https-github-com-speidy-bmw-swe\outputs\nbt_unpack_python3.py")
spec=importlib.util.spec_from_file_location("nbt_unpack",parser);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
source=Path(r"C:\Data\psdzdata\swe\swfl\swfl_0000271a.bin.007_051_002")
out=ROOT/"outputs/NBT_Evo_startup/swfl_0000271a_007_051_002"
if out.exists():raise FileExistsError(out)
records=list(m.parse_records(source));out.mkdir(parents=True)
active={};manifest=[]
with source.open("rb") as stream:
 for r in records:
  meta=r["metadata"]
  if "/eva/images/" not in meta.get("TargetPath","") or not r["chunks"]:continue
  name=meta["Name"]
  if Path(name).name!=name:raise ValueError(name)
  path=out/"original"/name;path.parent.mkdir(exist_ok=True)
  append=meta.get("Append","").lower()=="on"
  if append:
   if name not in active:raise ValueError("append without initial record")
   info=active[name]
  else:
   if name in active:raise ValueError("duplicate file "+name)
   info={"name":name,"target_path":meta["TargetPath"],"source":str(source),"records":[],"bytes":0,"chunks":[]};active[name]=info;manifest.append(info)
  with path.open("ab" if append else "xb") as target:
   for offset,length in r["chunks"]:
    stream.seek(offset);data=stream.read(length)
    if len(data)!=length:raise ValueError("truncated payload")
    target.write(data);info["bytes"]+=length;info["chunks"].append([offset,length])
  info["records"].append(r["record"])
 for info in manifest:
  h=hashlib.sha256()
  for offset,length in info["chunks"]:stream.seek(offset);h.update(stream.read(length))
  data=(out/"original"/info["name"]).read_bytes();info["sha256"]=hashlib.sha256(data).hexdigest()
  if len(data)!=info["bytes"] or info["sha256"]!=h.hexdigest():raise ValueError("verification failed")
(out/"manifest.json").write_text(json.dumps({"source":str(source),"files":manifest,"verification":"SHA256 matches original SWFL payload chunks"},indent=2))
print(json.dumps({"output":str(out),"files":len(manifest),"bytes":sum(x["bytes"] for x in manifest)},indent=2))
