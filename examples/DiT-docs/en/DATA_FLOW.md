# Data flow in DiT

[Overview](OVERVIEW.md) · [Code structure](CODE_STRUCTURE.md) · [User guide](USER.md)

## From training images to a checkpoint

```mermaid
flowchart TD
    Data["One directory per class"] -->|ImageFolder| Load["DistributedSampler + DataLoader"]
    Load -->|Crop, flip, normalize| VAE["VAE.encode"]
    VAE -->|Sample and scale by 0.18215| Q["q_sample"]
    Noise["Timestep t and Gaussian noise"] -->|Add noise at t| Q
    Load -->|Class y| DiT["DiT.forward"]
    Q -->|Noisy latent and t| DiT
    DiT -->|Noise and variance predictions| Loss["training_losses"]
    Loss -->|Backpropagate the batch mean| Opt["DDP + AdamW"]
    Loss -->|Average across ranks| Log["Terminal and log.txt"]
    Opt -->|Update model and EMA| Ckpt["Periodic .pt checkpoint"]
```

Let `S` be the image width and height in pixels, `L = S / 8` the width and height of the latent grid, and `B` the batch size on one process. The example below follows a batch of 256×256 images through DiT-XL/2.

### Where images and labels part ways

The [training script](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L157-L206) uses `ImageFolder` to assign a label `y` to each image. The [lexicographic order of class directory names](https://github.com/pytorch/vision/blob/main/torchvision/datasets/folder.py#L36-L47) determines the IDs. Keep a copy of that mapping when you train on your own data. The checkpoint omits it.

At the start of each epoch, `sampler.set_epoch(epoch)` changes the shuffle order. The [distributed sampler](https://docs.pytorch.org/docs/2.8/data.html#torch.utils.data.distributed.DistributedSampler) repeats indices when necessary to give each process the same number of items. Each `DataLoader` then drops its last incomplete batch. If no process has a full batch, that epoch produces no updates.

While the shorter edge is at least twice the target size, `center_crop_arr` halves both dimensions. It then uses bicubic interpolation to bring the shorter edge to `S` and crops a square from the center. After a random horizontal flip, the loader converts the image to a tensor and maps pixel values from `[0, 1]` to `[-1, 1]`. The image goes to the VAE. Its label goes directly to DiT.

### Why four channels become eight

| Stage | Shape for DiT-XL/2 | What the tensor holds |
| --- | --- | --- |
| Preprocessed images | `[B, 3, 256, 256]` | Normalized RGB values |
| VAE encoder | `[B, 4, 32, 32]` | A sample from the VAE posterior multiplied by `0.18215` |
| `q_sample` | `[B, 4, 32, 32]` | The latent after adding noise at each image's chosen timestep |
| `PatchEmbed` and positional encoding | `[B, 256, 1152]` | One vector per 2×2 latent patch, plus its position |
| `FinalLayer` | `[B, 256, 32]` | Eight values for each of the four sites in a patch |
| `unpatchify` | `[B, 8, 32, 32]` | Four noise predictions and four values that determine the reverse log variance at each site |

The training loop draws a timestep `t` uniformly from 0 through 999 for each image. The diffusion process uses a linear schedule for the noise variance. [`q_sample`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L215-L230) uses cumulative coefficients to mix the clean latent with Gaussian noise in a single operation. Index 0 already includes the first increment of noise.

During training, [`LabelEmbedder`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L67-L94) has a 10% chance of replacing each class ID with the null ID. The sum of the label and timestep embeddings conditions every Transformer block. The token count stays constant.

[`training_losses`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L715-L787) returns a vector per loss term. For each image, `loss = mse + vb`. The first term measures the error in predicting the noise that went into `q_sample`. The variational term uses a detached copy of the noise prediction, so its gradients flow through the variance output. The [reverse distribution calculation](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L285-L293) converts each variance output into a weight for combining the clipped posterior log variance with the log of the current noise variance.

### What the log and checkpoint capture

The [training loop](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L183-L249) averages `loss` over the local batch. DistributedDataParallel (DDP) synchronizes gradients during backpropagation. Before training, the exponential moving average (EMA) model copies the synchronized weights. After each AdamW step, the update is `ema = 0.9999 × ema + 0.0001 × model`.

- `Train Loss` averages the local batch losses since the previous log entry, then averages those means across ranks. `Train Steps/Sec` uses rank 0's clock. The log omits the individual `mse` and `vb` terms and any partial window at the end.
- The step counter continues across epochs. Logging and checkpointing run at independent intervals. The checkpoint filename carries the step number. Inside, `model` and `ema` hold the weights after that update, alongside the optimizer state and the parsed training arguments.

## From a checkpoint to generated images

```mermaid
flowchart TD
    Input["Gaussian noise and classes"] -->|Initialize| Loop["p_sample_loop"]
    Loop -->|Latent, timestep, labels| Model["DiT.forward or forward_with_cfg"]
    Weights["Official or local checkpoint"] -->|Load via find_model| Model
    Model -->|Noise and variance predictions| Step["p_sample"]
    Step -->|Updated latent| Loop
    Step -->|Undo scaling at final step| Decode["VAE.decode"]
    Decode -->|sample.py builds a grid| Grid["sample.png"]
    Decode -->|sample_ddp.py saves images| PNG["Numbered PNG files"]
    PNG -->|Rank 0 reads first N files| NPZ["arr_0 in the .npz archive"]
```

[`find_model`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/download.py#L18-L43) checks the cache for an official filename and downloads the file if it is missing. For a local checkpoint from `train.py`, it selects the `ema` weights. The choice of VAE decoder is independent of the choice of DiT weights.

### What happens at each denoising step

[Single-process sampling](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample.py#L46-L68) uses eight fixed class IDs. [Distributed sampling](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L108-L132) draws labels uniformly with replacement on each rank. Both start with standard Gaussian noise of shape `[B, 4, L, L]`.

For classifier-free guidance (CFG), each process duplicates its batch of noise. The first half gets class labels and the second gets null labels. At each step, [`forward_with_cfg`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L250-L266) duplicates the first half of the current latents again so the two predictions refer to identical inputs. It computes the following estimate and copies it into both halves.

```text
guided_noise = unconditional_noise + cfg_scale × (conditional_noise - unconditional_noise)
```

**Only the first three latent noise channels receive guidance.** Each branch keeps its own fourth noise channel and all four variance channels. The sampler discards the second half of the batch before decoding. `sample.py` always builds this paired batch. At `cfg_scale = 1`, `sample_ddp.py` runs only the conditional branch and decodes the entire batch.

[`SpacedDiffusion`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/respace.py#L65-L129) selects timesteps from the training schedule and recomputes the noise variance between consecutive retained steps. With 250 sampling steps, the loop counts down from 249 to 0 while the model sees the corresponding original indices from 999 to 0. [`p_sample`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L402-L417) adds no fresh noise at the last step. Intermediate predictions stay in memory. The sampler divides the final latent by `0.18215` before decoding.

### Trace an array index to a PNG and a rank

The single-process script passes `[-1, 1]` as the normalization range to `save_image` and arranges four images per row. The distributed script computes `127.5 × value + 128`, clamps to `[0, 255]`, moves channels to the last dimension and converts to `uint8` before saving each image.

Suppose there are `W` processes, each generating `b` images per batch, and the archive needs `N` images. The [PNG writer](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L94-L145) assigns image `i` on rank `r` in batch `k` the index `k × W × b + i × W + r`. All indices start at zero. The writer rounds up to a whole number of batches, producing `ceil(N / (W × b)) × W × b` PNGs. After all ranks finish, [rank 0 reads the PNGs in numeric order](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L28-L42) and packs the first `N` into the archive.

For example, request 10 images on two GPUs with two images per GPU per batch. The directory holds `000000.png` through `000011.png`. The archive contains indices 0 through 9. Rank 1 wrote `000007.png` in the second batch, so its pixels appear at `arr_0[7]`. Neither the PNGs nor the array store the generated class IDs, seeds or latents. The array index alone cannot tell you which class the model sampled.

See [how to check the saved files](USER.md#check-the-outputs) for a read-only example.
