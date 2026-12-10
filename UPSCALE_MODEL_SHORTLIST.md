# Tiny Upscaling Model Shortlist

Research snapshot: 2026-12-09. These are candidates for the
[24-tile pilot](tiny-upscale-pilot.json), not verified winners. No new weights
were downloaded or tested for this shortlist.

All three candidates are native 2× PyTorch ESRGAN models. Their listed model
licenses restrict commercial use, and their training materials include
third-party copyrighted work. The model license, training-data rights, and
rights in generated outputs are separate questions; the CC0 status of the
input corpus does not settle them. OpenModelDB's license descriptions are
community metadata and not legal advice. Check the actual model terms and
provenance for the intended use before relying on any candidate.

**Decision gate:** Explicitly approve each model's intended use before
downloading or running it. None is approved for download or use by this
document. Do not treat private experimentation as approval for commercial
production. If terms or provenance remain unclear, seek clarification from
the rights holder or appropriate legal advice.

## Candidates

### 1. Gen5 Alpha

- **Source:** [OpenModelDB: 2x Gen5 Alpha](https://openmodeldb.info/models/2x-Gen5-Alpha),
  by Joey, dated 2021-02-03. The page links to a `.pth` download on pCloud.
- **Fit:** 2×, **RGBA**; specifically listed for pixel art with transparency.
  Its native alpha handling makes it the strongest technical candidate for
  the transparent sprites, though no output quality has been verified.
- **Training:** The listing says 3,376 Gen 5 Pokémon sprites. Training-data
  permissions and the model's tendency to reproduce recognizable elements
  are not established. Review both before use.
- **License:** Listed as **CC-BY-NC-SA-4.0**, with attribution, noncommercial,
  and share-alike conditions. Commercial suitability requires a separate
  decision; do not assume the model license settles output rights.
- **Resources:** 64-feature, 23-block ESRGAN; listed weights are 63.7 MB.
  VRAM and runtime on the RTX 4080 have not been measured. Intended as a
  small-tile inference test, not training.

### 2. FakeFaith Lite

- **Source:** [OpenModelDB: 2x FakeFaith Lite](https://openmodeldb.info/models/2x-FakeFaith-Lite),
  by Joey, dated 2020-10-12. The page links to a `.pth` download.
- **Fit:** 2×, **RGB**; described as an attempt to preserve a pixel-art style.
  Its output quality on Tiny sprites is unknown. Alpha would require separate
  handling and review of edges.
- **Training:** The listing reports 24,110 SpongeBob Season 11 frames,
  downscaled with nearest-neighbor for high- and low-resolution pairs.
  Training-data permissions are not established; cartoon frames are also a
  poor match for small game sprites.
- **License:** Listed as **CC-BY-NC-SA-4.0**, with attribution, noncommercial,
  and share-alike conditions. Intended use and output rights need review.
- **Resources:** 32-feature, 12-block ESRGAN; listed weights are 19.2 MB.
  Actual VRAM and runtime on the RTX 4080 have not been measured.

### 3. Faithful

- **Source:** [OpenModelDB: 2x Faithful](https://openmodeldb.info/models/2x-Faithful),
  by Joey, dated 2019-09-08. The page links to a `.pth` download on Google
  Drive.
- **Fit:** 2×, **RGB**; trained on paired 16×16 and 32×32 pixel-art
  textures, making it relevant to the requested scale. Minecraft textures
  differ from Tiny characters and props, so quality is uncertain. Alpha
  would need separate handling and edge review.
- **Training:** The listing reports 2,858 pairs using default Minecraft
  1.13/1.14 resources and Faithful 32×32 textures. Permissions for the
  historical training data are not established.
- **License:** Listed as **CC-BY-NC-4.0**, with attribution and noncommercial
  conditions. Intended use and output rights need review.
- **Resources:** 64-feature, 23-block ESRGAN; listed weights are 63.7 MB.
  Actual VRAM and runtime on the RTX 4080 have not been measured.

## Comparison implications

- Weight file size is not a VRAM requirement. The GPU and existing optional
  PyTorch/Spandrel setup are a plausible starting point for these small
  inputs, but compatibility, minimum input sizes, memory, and runtime must be
  checked with the actual approved files.
- The current `compare-upscale` command only accepts 4× RGB models. Story 3
  must add or use a separate path for native 2× RGB and RGBA inference.
  Record alpha handling and compare all candidates on the same inputs.
- Compare against nearest-neighbor and the existing 4×→2× PixelPerfectV4
  baseline, not against one another alone. PixelPerfectV4's
  [listing](https://openmodeldb.info/models/4x-PixelPerfectV4) identifies its
  model license as WTFPL and its training set as random anime images;
  training-data rights and suitability for production remain unverified.
- No commercially cleared pixel-art candidate has been established by this
  shortlist. If those terms are required, seek a model with verifiable
  permissive terms and training provenance, obtain permission, or consider the
  later adaptation/training alternatives. A baseline comparison is not proof
  that any candidate is production-ready.

Sources: model listings above and
[OpenModelDB's license notes and disclaimer](https://openmodeldb.info/docs/licenses).
