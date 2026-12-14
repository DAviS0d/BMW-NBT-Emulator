"""Prepare a verified local firmware envelope for the Pi; no remote execution."""
import argparse
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tarfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, default=ROOT / 'work/bridge-v2/ifs/walthread_keyboard_dma_v2_prio.ifs')
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('nbt_boot', ROOT / 'outputs/NBT_emulation_research/boot_experiment.py')
    boot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(boot)
    out = ROOT / 'outputs/raspberry-pi'
    out.mkdir(parents=True, exist_ok=True)
    envelope = out / 'nbt-tcg.elf'
    manifest = boot.make_envelope(args.source.resolve(), envelope, provide_memory=True,
                                  memory_layout='nbt-map', startup_max_cpus=1,
                                  qemu_clock_adapter=True, qemu_apic_hz=1_000_000_000)
    with envelope.open('rb') as source:
        manifest['envelope_sha256'] = hashlib.file_digest(source, 'sha256').hexdigest()
    with envelope.open('rb') as source, gzip.open(out / 'nbt-tcg.elf.gz', 'wb', compresslevel=3) as dest:
        shutil.copyfileobj(source, dest)
    with tarfile.open(out / 'shader-cache.tar.gz', 'w:gz') as archive:
        archive.add(ROOT / 'work/graphics-port/host/shader-cache', arcname='shader-cache')
    (out / 'firmware-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
