# physiology-core

Local-first personal physiology: connect anatomical identity, geometry, movement definitions, authored observations and historical executions. This first pass is deliberately an asset-pipeline experiment, not the React/FastAPI application.

## Run on Arch Linux

```sh
sudo pacman -S --needed blender python curl git
bash anatomy/fetch.sh
```

The default fetch obtains official metadata and only the 11 source OBJ members needed for the experiment via HTTP range requests; it checks archive revision consistency and original ZIP CRCs. If the server stops supporting ranges, run `bash anatomy/fetch.sh --full` to download the complete 136 MiB archive. No third-party download service is used.

Outputs (gitignored):
- `anatomy/generated/right_upper_limb.glb`: independently named nodes in one scene.
- `anatomy/generated/parts/FMA*.glb`: individual assets with the same global frame.
- `anatomy/generated/manifest.json`: concept, representation and element IDs, bounds, counts, source SHA-256, attribution, license, conversion and local muscle groups.

Open the combined GLB in Blender (File > Import > glTF 2.0) and frame all objects with Home. Select a named node in the Outliner. The next pass can consume the file in Three.js, using GLTFLoader and Raycaster; node extras.anatomy_id is the lookup key. Application data will remain in a separate local SQLite database outside Git. Do not store personal measurements in this repo.

## Research and validation (2026-12-28)

**Recommended source:** BodyParts3D release 4.0 IS-A tree, 99%-reduced polygon archive (2,234 meshes). Metadata consists of TSV concept/name/representation records, concept-to-element mapping (can be many-to-many), and separate IS-A/PART-OF relationship tables. Use concept ID for anatomical identity and element ID for source geometry. Some compound concepts lack a dedicated mesh. Model-specific geometry is not automatically the anatomy ontology.

- [Official download](https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html)
- [Release documentation](https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/README_e.html)
- [License](https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html)
- [License update notice](https://dbarchive.biosciencedbc.jp/update_histories/180)

Attribution: BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International. The official archive specifies CC BY 4.0; old headers may be outdated. GLB output is adapted: selection, mm-to-m conversion, Z-up to Y-up, display materials and metadata. No per-object centering; the coordinate transform is (x,y,z) -> (x,z,-y)/1000. Source OBJ headers explicitly state mm and FMA IDs; sampled left humerus/brachialis have positive X, right negative X. Preserve anatomical laterality, not screen left/right.

Downloaded and CRC-validated original 11 right-side meshes plus two left-side comparison meshes from the official archive; full archive transfer timed out, so we used byte ranges. Blender 4.3.2 converted 11 right-side meshes (26,970 imported vertices and 46,390 faces), with one combined GLB (~913 KiB) and 11 individual GLBs. The verifier checks all node names, custom IDs, and exported bounds against the coordinate transform. The importer separately checks its bounds against raw OBJ vertices. This is geometry verification, not medical or biomechanical validation. Sample-input checksum differs from the full archive; individual original OBJ checksums are retained.

| Structure | FMA | source OBJ |
|---|---|---|
| Right scapula | FMA13395 | FJ3384 |
| Right humerus | FMA23130 | FJ3368 |
| Right radius | FMA23464 | FJ3349 |
| Right ulna | FMA23467 | FJ3391 |
| Right biceps short head | FMA37684 | FJ1512 |
| Right biceps long head | FMA37686 | FJ1478 |
| Right triceps medial head | FMA37695 | FJ1480 |
| Right triceps lateral head | FMA37697 | FJ1477 |
| Right triceps long head | FMA37699 | FJ1479 |
| Right brachialis | FMA37668 | FJ1486 |
| Right brachioradialis | FMA38486 | FJ1487 |

### Z-Anatomy comparison

[Blender repository](https://github.com/Z-Anatomy/Models-of-human-anatomy) publishes Z-Anatomy.zip (86,734,957 bytes), containing Startup.blend (~307 MB uncompressed), and a separate TA2.csv. The [Unity repository](https://github.com/Z-Anatomy/Unity-app_Z-Anatomy) provides muscular and skeletal FBX files, among others. [Z-LICENSE](https://docs.google.com/document/d/1peWW_7IiVgTTAwcI_auv38YSJ6qGWRuTMxzzhkRpXIk/edit) describes component terms; the README gives CC BY-SA 4.0 generally and identifies some noncommercial third-party contributions. Z-Anatomy geometry should not be relabeled as CC BY 4.0. No Z-Anatomy assets redistributed here.

Downloaded the Blender template; full opening exceeded environment memory, but bpy.data.libraries.load selectively loaded the objects, with 7,184 named objects listed overall (not all meshes). Tested exact right-side names in export_z_arm.py, exported 11 separate meshes to GLB by copying source mesh objects and retaining world transforms. Z-Anatomy uses metre-scale world coordinates already; right humerus bounds differ from BodyParts3D (Z approx 1.087–1.405 m vs 1.029–1.337 m). Do not directly overlay these distinct frames/poses. No automatic cross-catalog identifier mapping or geometric registration has been validated. Z is a potential later source, not the first source of truth.

## Next pass

1. Load manifest and the combined GLB in a React/Three.js frontend.
2. Select geometry by raycasting and resolve stable anatomical identity through FastAPI/SQLite.
3. Persist notes, movement definitions, many-to-many anatomy associations and independent execution records. Groups for whole biceps/triceps are local identifiers, not claimed FMA concepts.
4. Retrieve a single execution via either associated anatomical structure across restarts.
5. Move the curated import list into a configurable registry before general anatomy expansion.

The dataset is a generic adult male model, not a scan of the user; mesh dimensions do not measure personal strength, muscle forces or injury risk. Workouts and biomechanical estimates are distinct records.
