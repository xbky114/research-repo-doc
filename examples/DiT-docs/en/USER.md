# Run DiT and check the outputs

[Quick start](#quick-start) · [Training and distributed sampling](#training-and-distributed-sampling) · [Check the outputs](#check-the-outputs) · [Command-line reference](#command-line-reference) · [Overview](OVERVIEW.md)

## Quick start

Run `sample.py` to generate a grid of eight images from a pretrained model. It uses CUDA when available and falls back to the CPU. You don't need ImageNet for sampling. Training and distributed sampling both require CUDA, NCCL and `torchrun`.

If you already have DiT, start in the repository root that contains `environment.yml`. If you have only these guides, check out the revision they describe.

```bash
git clone https://github.com/facebookresearch/DiT.git
cd DiT
git checkout ed81ce2229091fd4ecc9a223645f95cf379d582b
```

The [environment file](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/environment.yml) specifies Python ≥ 3.8, PyTorch ≥ 1.13, torchvision and `pytorch-cuda=11.7`. It installs timm, diffusers and accelerate through pip. Several packages have no version pin. For distributed sampling, choose Python ≥ 3.9 because `sample_ddp.py` uses [`BooleanOptionalAction`](https://docs.python.org/3/library/argparse.html#argparse.BooleanOptionalAction).

For CPU sampling, the [upstream setup notes](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/README.md#setup) suggest removing the CUDA dependencies. Make a copy of the environment file, remove its `pytorch-cuda` entry and point `-f` at the copy.

```bash
conda env create -f environment.yml
conda activate DiT
python sample.py
```

The first run needs network access unless you already have the DiT-XL/2 weights and the VAE cached. The progress bar counts reverse diffusion steps. When the command exits successfully, open **`sample.png`** in the current directory. Expect two rows of four images. Each successful run overwrites the grid. Check the modification time because a failed run can leave the previous grid in place.

- The default grid uses 256×256 images. To select the other official checkpoint, run `python sample.py --image-size 512 --seed 1`.
- [`download.py`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/download.py#L15-L50) caches official weights under `pretrained_models/` in the current directory. You can also put the [256 checkpoint](https://dl.fbaipublicfiles.com/DiT/models/DiT-XL-2-256x256.pt) or [512 checkpoint](https://dl.fbaipublicfiles.com/DiT/models/DiT-XL-2-512x512.pt) there under its original filename. Running `python download.py` takes no arguments and loads both checkpoints, downloading any missing files.
- Diffusers loads `stabilityai/sd-vae-ft-ema` or `stabilityai/sd-vae-ft-mse` and manages its own cache. Before launching multiple processes against an empty shared cache, run the single-process sampler once with the same resolution and `--vae` to avoid concurrent downloads.

To choose classes, edit [`class_labels`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample.py#L46-L47) or set the list in [Colab](https://colab.research.google.com/github/facebookresearch/DiT/blob/main/run_DiT.ipynb). The script has no class-list flag. The notebook defaults to the `ema` VAE and `sample.py` defaults to `mse`.

## Training and distributed sampling

Run the following DiT commands from the repository root with the environment active. The examples use one node and one process per visible GPU. Set `--nproc_per_node` to the number of GPUs you want to use. Even for one GPU, use `torchrun` so the scripts receive [distributed environment variables](https://docs.pytorch.org/docs/2.8/elastic/run.html) including `RANK`, `WORLD_SIZE`, `MASTER_ADDR` and `MASTER_PORT`. Set `CUDA_VISIBLE_DEVICES` before launch if you want to restrict which GPUs the processes see.

### Train on a directory of images

Replace `/path/to/imagenet/train` with the training root. Each immediate subdirectory represents one class, as in `train/n01440764/*.JPEG`. This example assumes 1,000 classes and trains DiT-S/4 for one epoch on one GPU.

```bash
torchrun --standalone --nnodes=1 --nproc_per_node=1 train.py \
  --data-path /path/to/imagenet/train --model DiT-S/4 \
  --epochs 1 --global-batch-size 16 --log-every 100 --ckpt-every 10000
```

Rank 0 prints the experiment directory. The global batch size must be divisible by the process count. Each process needs at least one full local batch for training to make an update. This example saves every 10,000 steps. Reduce `--ckpt-every` for shorter runs. **Training ends without an extra save at the final step.**

To sample your own checkpoint, match the model, image size and class count used in training. This command assumes the run above started with an empty `results/` directory and reached step 10,000.

```bash
python sample.py --model DiT-S/4 --image-size 256 --num-classes 1000 \
  --ckpt results/000-DiT-S-4/checkpoints/0010000.pt
```

Load files only from sources you trust. A training checkpoint includes an `argparse.Namespace` object. Starting with [PyTorch 2.6](https://docs.pytorch.org/docs/2.8/notes/serialization.html), the default `torch.load` settings can reject that type. If you see `Weights only load failed`, check the PyTorch version and the origin of the file. The sampler also accepts a plain state dictionary.

If you trained on a different number of classes, check the null label before sampling. Both samplers use the fixed ID `1000` for classifier-free guidance (CFG). The single-process sampler also uses a fixed list of eight class IDs. For an unguided batch, use `sample_ddp.py` with your `--ckpt`, `--model`, `--image-size` and `--num-classes` plus `--cfg-scale 1`. This skips the null-label branch. For guided sampling, first [check the label embedding and its callers](CODE_STRUCTURE.md#change-class-conditioning-or-guidance).

### Generate a batch for evaluation

This example uses two GPUs to prepare an archive of 10 images. Each GPU generates two images per batch. Pick a fresh `--sample-dir` for each run. For one GPU, set `--nproc_per_node` to `1`.

```bash
torchrun --standalone --nnodes=1 --nproc_per_node=2 sample_ddp.py \
  --sample-dir samples/demo --per-proc-batch-size 2 --num-fid-samples 10
```

Rank 0 prints the PNG directory and the number of images the workers will generate. The first progress bar tracks sampling. Wait for rank 0 to finish building the archive as well. All processes need access to the same output directory.

To prepare inputs for FID-50K, change `--num-fid-samples` to `50000` and choose another output directory. Allow enough host memory for two copies of the pixel data plus overhead. Rank 0 reads the individual images into a list and then stacks them into a new array.

DiT stops after writing the inputs for evaluation. To compute metrics, follow the [ADM evaluation instructions](https://github.com/openai/guided-diffusion/blob/main/evaluations/README.md) to install the evaluator's dependencies separately and obtain a reference batch for the same dataset and resolution. Run this command from ADM's `evaluations/` directory. Substitute the reference path first and the generated archive second.

```bash
python evaluator.py /path/to/reference.npz /path/to/generated.npz
```

## Check the outputs

### Training logs and checkpoints

Look for `log.txt` and `checkpoints/` in the directory printed by rank 0. Its name is `<index>-<model>`. The index counts entries matched by `glob("*")` under the results directory and uses at least three digits. Slashes in the model name become hyphens. Deleting earlier runs or launching two jobs at once can cause name collisions. Use separate `--results-dir` values to avoid appending to an old log or overwriting a checkpoint at the same step.

```bash
run=results/000-DiT-S-4
grep -E 'Beginning epoch|Train Loss|Saved checkpoint to|Done!' "$run/log.txt" | tail -n 12
ls -lh "$run/checkpoints/"
```

- `step` counts optimizer updates across epochs. `Train Loss` averages losses across ranks and over the logging window. `Train Steps/Sec` uses the clock on rank 0. See [how the training loop aggregates these values](DATA_FLOW.md#what-the-log-and-checkpoint-capture).
- For each `Saved checkpoint to` line from this run, look for a nonempty `.pt` file with a step number padded to at least seven digits. Its fields are `model` for the training weights, `ema` for the moving average, `opt` for the optimizer state and `args` for the parsed arguments. The sampler selects `ema` automatically. The separate `--vae ema` option chooses the autoencoder.
- A final `Done!` in the log and a successful exit indicate that the training loop finished. A short run can reach `Done!` without writing a checkpoint. The script has no resume flag. Running it again starts training from scratch.

### Numbered PNGs and the NPZ archive

Under `--sample-dir`, look for a directory and a sibling archive with the same base name. The two-GPU example produces this layout.

```text
samples/demo/
├── DiT-XL-2-pretrained-size-256-vae-ema-cfg-1.5-seed-0/
│   ├── 000000.png
│   ├── ...
│   └── 000011.png
└── DiT-XL-2-pretrained-size-256-vae-ema-cfg-1.5-seed-0.npz
```

For a custom checkpoint, the script replaces `pretrained` with the checkpoint basename after removing `.pt`. The name omits the sampling step count, process count, batch size, requested image count and TF32 setting. Reruns overwrite files from index 0 and leave older higher-numbered files in place. Interrupted runs cannot resume at the first missing index.

Look for `Saved .npz file to` followed by `Done.`, a successful exit and fresh file timestamps. The archive contains one array, `arr_0`, with shape `[N, S, S, 3]` and dtype `uint8`. The axes are image index, height, width and RGB channel. `N` is the requested image count and `S` the side length in pixels.

This read-only check inspects the array header and size without loading all the pixels. For another run, change the folder, requested count `n` and side length `s`.

```bash
python - <<'PY'
from pathlib import Path
from zipfile import ZipFile
from numpy.lib import format as fmt

folder = Path("samples/demo/DiT-XL-2-pretrained-size-256-vae-ema-cfg-1.5-seed-0")
n, s = 10, 256
with ZipFile(str(folder) + ".npz") as archive:
    assert archive.namelist() == ["arr_0.npy"]
    with archive.open("arr_0.npy") as f:
        version = fmt.read_magic(f)
        reader = {(1, 0): fmt.read_array_header_1_0, (2, 0): fmt.read_array_header_2_0}
        shape, _, dtype = reader[version](f)
        print("arr_0", shape, dtype)
        assert shape == (n, s, s, 3) and dtype.name == "uint8"
        assert archive.getinfo("arr_0.npy").file_size == f.tell() + n * s * s * 3
print("PNG", len(list(folder.glob("*.png"))))
PY
```

The two-GPU example should leave 12 consecutive PNGs and archive the first 10. To inspect the eighth image, open `000007.png`. The [indexing rule](DATA_FLOW.md#trace-an-array-index-to-a-png-and-a-rank) explains the extra PNGs. The header and file size confirm the expected layout but cannot detect every form of image corruption.

## Command-line reference

Only `--data-path` on `train.py` is required. The parsers in [`train.py`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L253-L269), [`sample.py`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample.py#L71-L83) and [`sample_ddp.py`](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L149-L166) all support `-h` and `--help`. Options after the script name override that script's defaults. The environment file defines software dependencies. The samplers do not restore options from checkpoint `args`.

### All three scripts

| Option | Type or choices | Default | Effect |
| --- | --- | --- | --- |
| `--model` | String, see combinations below | `DiT-XL/2` | Select the model size and latent patch width. |
| `--image-size` | Integer, `256` or `512` | `256` | Side length of a square image in pixels. |
| `--num-classes` | Positive integer | `1000` | Number of real classes, excluding the null label. Match the training directories. |
| `--vae` | `ema` or `mse` | `ema` for training and distributed sampling, `mse` for single-process sampling | Select the VAE. Training uses its encoder and sampling uses its decoder. |

The [model registry](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L365-L370) has 12 entries. Combine any of `DiT-S`, `DiT-B`, `DiT-L` or `DiT-XL` with `/2`, `/4` or `/8`. Sampling without a checkpoint path requires `DiT-XL/2`, 1,000 classes and one of the two supported resolutions.

### Options shared by train.py and sample_ddp.py

| Option | Type | Default | Effect |
| --- | --- | --- | --- |
| `--global-seed` | Integer | `0` | Each process seeds PyTorch with `global_seed × world_size + rank`. The training sampler shuffles using the original global seed. |

### Both sampling scripts

| Option | Type | Default | Effect |
| --- | --- | --- | --- |
| `--ckpt` | Path string | `None` | Select official weights by resolution unless a local path is supplied. For a local file with an official name, include the directory, e.g. `./DiT-XL-2-256x256.pt`. |
| `--cfg-scale` | Float | `4.0` for single-process sampling, `1.5` for distributed sampling | CFG strength. Distributed sampling requires a value ≥ 1 and runs only the conditional branch at 1. Single-process sampling always pairs both branches. |
| `--num-sampling-steps` | Integer | `250` | Reverse diffusion steps per batch. Use 2 to 1,000. A single step leaves the posterior log variance table empty. Values over 1,000 exceed the training schedule. |

### Only sample.py

| Option | Type | Default | Effect |
| --- | --- | --- | --- |
| `--seed` | Integer | `0` | PyTorch seed for single-process sampling. |

### Only sample_ddp.py

| Option | Type | Default | Effect |
| --- | --- | --- | --- |
| `--sample-dir` | Path string | `samples` | Parent directory for the PNG folder and sibling NPZ archive. |
| `--per-proc-batch-size` | Positive integer | `32` | Images produced per process per batch. CFG doubles the model input batch. |
| `--num-fid-samples` | Positive integer | `50000` | Number of images to include in the final archive. |
| `--tf32` / `--no-tf32` | Boolean flag, no value | `True` | Allow or disable TF32 for CUDA matrix multiplication. This can affect numerical results. |

### Only train.py

| Option | Type | Default | Effect |
| --- | --- | --- | --- |
| `--data-path` | Path string | **Required** | Training root with one subdirectory per class. |
| `--results-dir` | Path string | `results` | Parent directory for experiment folders. |
| `--epochs` | Integer | `1400` | Training epochs. The sampler reshuffles the dataset each epoch. |
| `--global-batch-size` | Positive integer | `256` | Total images per update across processes. Must be divisible by the process count. |
| `--num-workers` | Nonnegative integer | `4` | DataLoader workers per training process. Set to 0 to load in the training process. |
| `--log-every` | Positive integer | `100` | Optimizer steps between loss and speed reports. |
| `--ckpt-every` | Positive integer | `50000` | Optimizer steps between checkpoints. |

Training uses AdamW with a constant learning rate of `1e-4` and zero weight decay. Training and single-process sampling allow TF32 for CUDA matrix multiplication and cuDNN at startup. These settings have no flags in those scripts. For changes to the diffusion schedule, EMA decay or guidance channels, see the [code guide](CODE_STRUCTURE.md).
