# Tiny Upscaling Model Shortlist

Research snapshot: 2026-12-09. The intended outputs are for a commercial
product. The [24-tile pilot](tiny-upscale-pilot.json) remains available, but
**no pretrained pixel-art upscaler has been cleared for this purpose**.
No new weights were downloaded or tested.

## Result: blocked on a suitable pretrained model

The following 2× pixel-art models were investigated and rejected for this
project because the listings specify noncommercial terms:

| Model and source | Channels | Listed model license | Reported training data |
| --- | --- | --- | --- |
| [Gen5 Alpha](https://openmodeldb.info/models/2x-Gen5-Alpha) | RGBA | CC-BY-NC-SA-4.0 | Gen 5 Pokémon sprites |
| [FakeFaith Lite](https://openmodeldb.info/models/2x-FakeFaith-Lite) | RGB | CC-BY-NC-SA-4.0 | SpongeBob Season 11 frames |
| [Faithful](https://openmodeldb.info/models/2x-Faithful) | RGB | CC-BY-NC-4.0 | Minecraft and Faithful 32×32 textures |

All three are PyTorch ESRGAN models. The listed weight sizes are 63.7 MB for
Gen5 Alpha, 19.2 MB for FakeFaith Lite, and 63.7 MB for Faithful; these are
not VRAM requirements. Compatibility, memory and runtime on the RTX 4080
have not been measured. RGB models would need separate alpha handling.

These are not approved for download or use. A model's license, training-data
rights, and rights in its outputs are distinct questions. OpenModelDB offers
its own [license notes and disclaimer](https://openmodeldb.info/docs/licenses);
its listings are community metadata, not proof of training-data permissions
or legal advice.

The previously tested [PixelPerfectV4](https://openmodeldb.info/models/4x-PixelPerfectV4)
is listed as WTFPL, but its training data is described only as random anime
images. Its training-data rights and provenance are unverified, so its
existing results are experimental references, not cleared commercial
assets. Do not generate further results with it for this project unless the
user approves after the provenance and intended use are resolved.

For comparison, [PixelForge](https://github.com/Priyanshu-Singh-git/pixelforge)
reports training on CC0 textures, but its code and weights are offered under
PolyForm Noncommercial, and its author says pixel-art sprites are not yet
handled. It is not a suitable commercially licensed pixel-art candidate.

## Further lead: 2xPublic RealPLKSR pretrain

The [2xPublic RealPLKSR pretrain release](https://github.com/Phhofm/models/releases/tag/2xPublic_realplksr_dysample_layernorm_pretrain)
by Philip Hofmann is a native 2× general-image upscaler, **not a pixel-art
model**. Its release lists Apache-2.0 for the model and reports a training
set of 4,297 tiles selected from over 56,000 images described as public
domain or CC0. The author's [validation dataset card](https://huggingface.co/datasets/Phips/PSISRD_val125)
describes the PSISRD training dataset as CC0. These are author claims, not
an independent audit of individual images or their rights.

The released
[training configuration](https://github.com/Phhofm/models/releases/download/2xPublic_realplksr_dysample_layernorm_pretrain/2xPublic_realplksr_dysample_layernorm_pretrain.yml)
has the generator pretrain path commented out and no explicit resume state,
but its command uses `--auto_resume`; this does not establish the full run
history or prove that no other pretrained weights were used. Confirm the
training lineage and source-image rights with the author before treating the
model as cleared. The release card and configuration also describe a
training workflow that may have additional dependency terms.

This is a plausible *experimental* lead, not a vetted recommendation:

- The release provides `.pth` and `.safetensors` weights of roughly 30 MB.
  The locally installed Spandrel 0.4.2 has code for RealPLKSR, DySample and
  LayerNorm with RGB input and output, but the actual weights, minimum input
  size, GPU memory, and runtime have not been tested. RGB inference would
  need separate alpha handling.
- It was trained on general imagery rather than Tiny-style pixel art; crisp
  16×16 sprites and added 32×32 detail may not be well served. It should be
  compared against nearest-neighbor and judged visually, not assumed to
  outperform it.
- The author's [real_nn release](https://github.com/Phhofm/models/releases/tag/2xPublic_realplksr_dysample_layernorm_real_nn)
  also lists Apache-2.0 and public-domain training imagery, but its
  [configuration](https://github.com/Phhofm/models/releases/download/2xPublic_realplksr_dysample_layernorm_real_nn/2xPublic_realplksr_dysample_layernorm_real_nn.yml)
  names an earlier GAN checkpoint as its pretrain. That checkpoint's complete
  lineage remains unverified. Here `nn` means no added training noise, not
  a guarantee of nearest-neighbor downsampling.

Neither variant is approved or downloaded. Confirm the provenance and obtain
the user's approval before using either for the commercial project.

## Alternatives to investigate

- **Keep looking for a pretrained upscaler** whose weights and dependencies
  permit the intended commercial use and whose training sources and any
  pretraining are sufficiently documented. Verify rights and attribution
  requirements independently; do not infer them from the code license alone.
- **Non-AI baselines:** nearest-neighbor and potentially pixel-art scaling
  algorithms can be evaluated locally. Check the license of any implementation
  before integration. These can reshape edges but cannot reliably invent the
  deliberate new detail the project wants.
- **Create or commission 32×32 examples** using appropriately licensed art,
  then investigate a model trained from scratch or with a vetted foundation.
  Artificially downscaled pairs alone do not guarantee faithful new detail.
- **Separate generation research:** [AMBER Pixel64 v0.3](https://github.com/DylanMartinLSC/amber-pixel64-model)
  is a text-to-image model, **not an upscaler**. Its authors describe CC0
  weights and training from scratch on a documented CC0/public-domain
  [dataset](https://github.com/DylanMartinLSC/amber-pixel64). They also note
  that source licensing relies on uploader claims and that the model can
  reproduce training sprites closely. Its 64×64 outputs, style fidelity,
  and suitability for this project are unverified; this is a possible later
  investigation, not a 32×32 upscaling solution or a legal clearance.

Do not download a model or transmit source assets to an external service
without explicit approval. Before Story 3 uses any model, document its
weights and dependency terms, training and pretraining provenance, and
intended use; obtain the user's approval. The existing GPU is a plausible
test device, but compatibility, VRAM and runtime for any alternative remain
unmeasured.
