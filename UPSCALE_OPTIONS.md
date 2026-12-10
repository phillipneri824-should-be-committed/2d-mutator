# Tiny Pack Upscaling Options

## Goal

Turn Tiny's 16×16 assets into useful **32×32 pixel art with added detail**,
while retaining their character and keeping originals untouched.

## Step 1 — Test pretrained models

The actionable breakdown is in [Tiny Upscaling Pilot Stories](UPSCALE_STORIES.md).

1. **Prepare a pilot:** Select 24 tiles from Tiny Dungeon and Tiny Town:
   characters, props, terrain, and three verified adjoining tile pairs.
   Record source paths and hashes.
2. **Select candidates:** Compare the existing nearest-neighbor and
   PixelPerfect results with up to three pretrained pixel-art models,
   prioritizing native 2× models. Check model licenses and training provenance
   before downloading.
3. **Run locally:** Use the RTX 4080 and save each model's outputs, settings,
   and weights hash under the separate working directory. Test transparency and
   both individual tiles and adjoining-tile context.
4. **Review side by side:** Check added detail, recognizable designs, crisp
   pixel edges, transparency, palette consistency, and tile seams. Include
   assembled scene previews—not just isolated sprites.
5. **Decide:** As a proposed target, at least **20 of 24 tiles** should be
   acceptable after minimal cleanup, with no unacceptable seams in the three
   adjoining pairs. The user makes the visual judgment.

If a model passes, expand the pilot to both packs and validate the resulting
32×32 assets before processing more.

## Step 2 — Adapt a model, if needed

Fine-tune a promising pretrained model on curated Tiny-style examples.

## Step 3 — Create training examples, if needed

Generate or redraw a small set of 32×32 examples, review them, and use approved
versions for training.
