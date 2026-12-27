"""Verify the transferred private firmware envelope before publishing it."""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import tarfile

ROOT = Path(__file__).resolve().parents[2]
assets = ROOT / 'outputs/raspberry-pi'
manifest = json.loads((assets / 'firmware-manifest.json').read_text())
temporary = assets / 'nbt-tcg.elf.tmp'
try:
    with gzip.open(assets / 'nbt-tcg.elf.gz', 'rb') as source, temporary.open('wb') as dest:
        shutil.copyfileobj(source, dest)
    with temporary.open('rb') as source:
        actual = hashlib.file_digest(source, 'sha256').hexdigest()
    if actual != manifest['envelope_sha256']:
        raise RuntimeError('Transferred firmware hash mismatch')
    temporary.replace(assets / 'nbt-tcg.elf')
finally:
    temporary.unlink(missing_ok=True)
with tarfile.open(assets / 'shader-cache.tar.gz', 'r:gz') as archive:
    for member in archive.getmembers():
        parts = Path(member.name).parts
        if not parts or parts[0] != 'shader-cache' or '..' in parts or member.issym() or member.islnk():
            raise ValueError('Unexpected shader archive member')
    archive.extractall(assets, filter='data')
print('FIRMWARE_HASH_VERIFIED ' + actual)
