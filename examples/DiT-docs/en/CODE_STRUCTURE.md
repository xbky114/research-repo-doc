# DiT code structure

[Overview](OVERVIEW.md) · [Data flow](DATA_FLOW.md) · [User guide](USER.md)

## Entry points and dependencies

These paths are relative to the DiT repository root. The tree covers training, sampling, checkpoint loading and the diffusion modules those paths call.

```text
DiT/
├── environment.yml             Conda environment and pip dependencies
├── train.py                    DDP training, EMA, logging and checkpoints
├── sample.py                   Single-process sampling for a fixed set of classes
├── sample_ddp.py               Parallel sampling, PNG numbering and NPZ assembly
├── run_DiT.ipynb               Standalone Colab sampling workflow
├── download.py                 Official weight cache and local checkpoint loading
├── models.py                   Model registry, embeddings, DiT blocks and guidance
└── diffusion/
    ├── __init__.py             create_diffusion configures the diffusion process
    ├── respace.py              Timestep selection and mapping to the training schedule
    ├── gaussian_diffusion.py   Forward noise, losses, reverse distribution and samplers
    └── diffusion_utils.py      Gaussian KL and discretized log likelihood for the loss
```

All three command-line entry points build the model with `DiT_models[args.model]` and the diffusion process with `create_diffusion`. Training passes a model wrapped in DistributedDataParallel (DDP) to `training_losses`. Sampling passes a bound method to `p_sample_loop`. Each sampling process runs its own model. The [notebook](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/run_DiT.ipynb) constructs `DiT_XL_2` directly and maintains its own sampling code.

## Change model size or image resolution

To add a variant, register a factory in [`DiT_models`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L328-L370). The keys supply the `--model` choices for all three scripts. Each factory sets depth, width, head count and patch size. The caller supplies `input_size` and `num_classes`. Both sampling scripts also check which models qualify for automatic downloads.

- The [DiT constructor](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L149-L180) takes the side length of the latent grid. Each script restricts the available image sizes and divides the pixel resolution by eight. When changing VAEs, check both scale factors, the model's input channels and the initial noise shape. The notebook and `sample.py` hard-code four noise channels.
- [Positional encoding](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L274-L321) assumes a square grid and an embedding width divisible by four. The width must also divide evenly across attention heads. Choose a patch size that divides the latent side length. [`unpatchify`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L218-L231) requires a perfect-square token count and returns `[B, C, H, W]`. Its docstring lists channels last, but its final reshape puts them second.
- `pos_embed` is frozen and still appears in the state dictionary. Changing the resolution can change its length. Changing the patch size also changes the input and output projection shapes. Both samplers call `load_state_dict` directly, without interpolating positions or resizing weights.

## Change class conditioning or guidance

[`DiT.forward(x, t, y)`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L233-L248) expects one timestep and one class ID per sample. Adding their embeddings yields a condition of shape `[B, D]`. Each `DiTBlock` predicts a shift, scale and gate for attention and a separate set for the MLP. `FinalLayer` uses only a shift and scale. If you change the conditioning layers, check how [`initialize_weights`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L182-L216) zeroes the modulation layers and the output projection.

[`LabelEmbedder`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L67-L94) reserves an extra embedding at index `num_classes` only when `dropout_prob > 0`. Training enables random label dropout with `model.train()`. Both samplers disable it with `model.eval()`. Changing the number of classes also affects the code that creates unconditional examples for classifier-free guidance (CFG).

| Caller or method | Contract to preserve |
| --- | --- |
| [`sample.py`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample.py#L46-L65) | All eight fixed IDs must be valid. The script always pairs them with null labels set to `1000`. |
| [`sample_ddp.py`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L108-L131) | It draws labels using the configured class count. It appends null labels set to `1000` only when the guidance scale exceeds 1. |
| [`run_DiT.ipynb`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/run_DiT.ipynb) | The notebook defines its own class list and null ID, then calls the guided method directly. |
| [`forward_with_cfg`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L250-L266) | The conditional half comes first, then the unconditional half. Return the full batch. The caller splits it after the sampling loop. |

With fewer than 1,000 classes, ID `1000` is out of bounds. With more than 1,000, it names a real class. When changing the guidance formula, check the `:3` slice. The current code guides three noise channels. Keep the variance outputs separate.

## Change the diffusion objective or sampler

[`create_diffusion`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/__init__.py#L10-L46) defaults to `EPSILON`, `LEARNED_RANGE` and `MSE`. The model and the diffusion factory each define their own `learn_sigma` switch. Both default to true, so an input with `C` channels needs a prediction with `2C` channels. To use fixed variance, update both switches and check the resulting checkpoint shapes.

| Change | Functions and assumptions |
| --- | --- |
| Loss function | [`training_losses`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L715-L787) sets the target and controls gradient flow through the two outputs. Return one `loss` value per example. The training loop takes the batch mean. |
| Prediction target | [`p_mean_variance`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L254-L332) reconstructs the clean latent and computes the reverse mean and variance. Its interpretation of the output channels must agree with the training target and the CFG calculation. |
| Timestep indexing | [`SpacedDiffusion`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/respace.py#L73-L129) wraps calls during training and sampling. Diffusion coefficients use indices into the shorter schedule. `_WrappedModel` maps each index to its original timestep once, before calling DiT. |
| Sampling algorithm | Both scripts and the notebook pass `device` and `clip_denoised=False` to [`p_sample_loop`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L419-L511). It returns the final `sample` tensor. Changing the step count alone keeps the DDPM sampler. |

## Change checkpoint contents or distributed execution

[Training](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L139-L155) copies the model for EMA before wrapping it in DDP. After DDP synchronizes the weights, the training loop initializes EMA from `model.module`. [`update_ema`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L39-L49) matches named parameters, including the frozen `pos_embed`. If a new module stores running statistics in buffers, decide how to update those separately.

The [checkpoint writer](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L232-L244) saves unwrapped weights without the DDP prefix. The [loader](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/download.py#L18-L29) returns the `ema` field when a local checkpoint has one. Otherwise it treats the entire object as a state dictionary. Update both ends if you rename fields. The checkpoint includes optimizer state, but the training entry point has no resume path.

[Training](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L116-L149) and [distributed sampling](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L53-L60) select the device by taking the global rank modulo the number of visible local GPUs. Training also passes `device_ids=[rank]` to DDP. A global rank on a second node can exceed the local device range. On one node with one process per GPU, these indices agree.

Keep the [PNG writer](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L134-L146) and [NPZ builder](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L28-L42) in sync when changing filenames or numbering. All ranks must reach the barriers, and rank 0 must see the images written by every process. See [how array indices map to files and ranks](DATA_FLOW.md#trace-an-array-index-to-a-png-and-a-rank).
