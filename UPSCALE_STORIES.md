# Tiny Upscaling Pilot Stories

These stories implement Step 1 of [Upscaling Options](UPSCALE_OPTIONS.md).
They are deliberately lightweight: work in order where dependencies are
listed, and keep the result of each story easy to review.

## 1. Curate a representative pilot

**Outcome:** A fixed, reproducible set of 24 tiles from Tiny Dungeon and
Tiny Town, including characters, props, terrain, and three verified adjoining
tile pairs.

The selection and join evidence are recorded in
[tiny-upscale-pilot.json](tiny-upscale-pilot.json). Paths are relative to the
corpus root; verify the hashes before using them. The joins are drawn from
Tiny Dungeon's original Tiled sample map, including one transparent object
join. They do not test Tiny Town seams. In each pair, `first` is left or top
and `second` is right or bottom. Map coordinates and source hashes are in the
manifest.

**Done when:**

- A manifest identifies all 24 source paths, SHA-256 hashes, pack, and
  subject; it identifies the three adjoining pairs and their orientation.
- The set includes transparent examples and the selected joins are verified
  against the original art, not inferred merely from atlas proximity.
- The original images remain unchanged; any copies or previews are in the
  separate working directory.

## 2. Shortlist pretrained models

**Outcome:** Suitable candidates for comparison, or a documented blocker and
alternatives if none can be cleared.

See [the model shortlist](UPSCALE_MODEL_SHORTLIST.md) for rejected candidates,
provenance, and alternatives. The intended use is commercial; no suitable
pretrained pixel-art upscaler has been cleared.

**Done when:**

- Up to three pixel-art candidates are documented, prioritizing native 2×
  models and noting RGB versus RGBA support, expected resource needs, source,
  license, and known training provenance.
- Unknown or restrictive terms are explicitly flagged for a decision before
  use; weights are downloaded only for approved candidates.
- If no additional suitable candidate is available, the blocker and possible
  alternatives are recorded rather than presenting the baseline as a success.

## 3. Run a reproducible local comparison

**Depends on:** Stories 1 and 2.

**Outcome:** Each approved model processes the same pilot set on the local
GPU, alongside the applicable baselines.

**Done when:**

- Every successful result is a 32×32 PNG, with transparency handled and
  recorded. Native 2× and RGBA models can be tested without forcing the
  current 4× RGB-only comparison path.
- The run records each input and model hash, model version, processing
  settings, output paths, and failures. Missing or failed outputs are visible.
- Outputs are written to new locations under the working directory. Inputs
  and existing outputs are never overwritten; source hashes are verified.
- Focused tests cover output dimensions, transparency handling, and refusal to
  overwrite or write into the corpus.

The existing PixelPerfect pilot results are historical experimental references,
not cleared commercial assets. Do not run that model or other candidates
unless the user approves after terms and provenance are resolved. Extend or
supplement `compare-upscale` only as needed. A chaiNNer chain is an option if
the same source-protection and reproducibility requirements are met.

### Non-AI experiment

The 24-tile pilot was also compared locally using nearest-neighbor, Scale2x
and Scale2xSFX from [ScaleNx](https://pypi.org/project/ScaleNx/) 2026.8.6.34
(Unlicense). The experiment script, input and output hashes, and previews
are stored with its outputs in the separate work directory; no scaler was
added as a project dependency. Fully transparent RGB was normalized before
processing; scaling operated on RGBA pixels.

All 72 results were verified as 32×32 RGBA PNGs using only normalized input
RGBA values.
Both Scale2x variants changed 23 of 24 tiles and changed the alpha silhouette
on nine, compared with nearest-neighbor. For the three Dungeon pairs, scaling
each tile independently produced the same pixels as scaling the pair together
for all methods; this does not establish that the joins are visually acceptable
or cover Town seams. The variants reshape existing pixels rather than inventing
new design detail. User review is still needed before treating either as
suitable or expanding to full packs; the AI comparison remains blocked.

## 4. Check adjoining tiles in context

**Depends on:** Stories 1 and 3.

**Outcome:** The three selected joins can be reviewed as assembled scenes, not
just as isolated tiles.

**Done when:**

- Each model's outputs for the three pairs are assembled in their recorded
  orientation beside the corresponding original and nearest-neighbor baseline.
- The previews reveal seams, transparency fringes, and geometry changes.
  Any context-aware processing and cropping are recorded in the run settings.
- Missing tiles or unusable previews are reported rather than silently omitted.

## 5. Review and choose

**Depends on:** Stories 3 and 4.

**Outcome:** The user can choose a model and processing pipeline, or decide
that pretrained approaches are insufficient.

**Done when:**

- Side-by-side previews identify each input, baseline, model, and variant.
- The user records pass/fail decisions for all 24 tiles and the three joins
  for each candidate, considering detail, design fidelity, crispness,
  transparency, palette, and seams.
- A candidate passes the proposed target only if at least **20 of 24 tiles**
  are acceptable after minimal cleanup and none of the three joins has an
  unacceptable seam. The user makes the visual judgment.
- The decision and limitations are recorded; if none passes, do not proceed
  to the full-pack story.

## 6. Expand the winning pipeline

**Depends on:** Story 5 and the user's approval of a passing candidate.

**Outcome:** Tiny Dungeon and Tiny Town have validated 32×32 outputs under the
working directory.

**Done when:**

- Every selected tile in both packs has an output and provenance; missing or
  failed items are reported. Originals and existing outputs remain unchanged.
- Outputs are checked for dimensions, transparency, completeness, and
  representative visual quality, including adjoining tiles.
- Any rebuilt tilemaps and metadata preserve ordering and layout. For the
  existing spaced sheets, 16×16 tiles with 1-pixel gaps become 32×32 tiles
  with 2-pixel gaps; packed sheets remain gapless.
- The output location, model, settings, and remaining limitations are
  documented so the run can be reproduced.
