#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $# -gt 1 || ( $# -eq 1 && $1 != --full ) ]]; then
  echo "Usage: $0 [--full]" >&2; exit 2
fi
# Never replace an expanded model with the original curated sample.
exec 9>.geometry.lock
flock 9
mkdir -p raw
base=https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST
download() {
  local name=$1
  if [[ ! -f raw/$name ]]; then
    curl --fail --location --retry 3 --output "raw/$name.part" "$base/$name"
    mv "raw/$name.part" "raw/$name"
  fi
}
if [[ -f generated/manifest.json ]]; then
  python verify_glb.py generated
  if [[ ${1:-} == --full ]]; then
    download isa_BP3D_4.0_obj_99.zip
  fi
  echo "Existing model retained. Use agent.py acquire-geometry to expand it."
  exit 0
fi
for name in isa_parts_list_e.txt isa_element_parts.txt isa_inclusion_relation_list.txt; do download "$name"; done
if [[ ${1:-} == --full ]]; then
  download isa_BP3D_4.0_obj_99.zip
  archive=raw/isa_BP3D_4.0_obj_99.zip
elif [[ $# == 0 ]]; then
  archive=raw/sample.zip
  [[ -f $archive ]] || python fetch_sample.py "$archive"
else
  echo "Usage: $0 [--full]" >&2; exit 2
fi
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P build_arm.py -- raw generated "$archive"
python verify_glb.py generated
