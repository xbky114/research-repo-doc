# DiT 使用指南

[快速启动](#快速启动) · [训练与批量采样](#训练与批量采样) · [检查产物](#检查产物) · [完整参数表](#完整参数表) · [研究概述](OVERVIEW.md)

## 快速启动

要看预训练模型生成的八张图，只需运行 `sample.py`。它优先使用 CUDA，也能在 CPU 上运行，无需准备 ImageNet。训练和批量采样都需要 CUDA、NCCL 和 `torchrun`。

已有 DiT 源码时，直接进入含 `environment.yml` 的仓库根目录。若只有文档，先克隆对应版本。

```bash
git clone https://github.com/facebookresearch/DiT.git
cd DiT
git checkout ed81ce2229091fd4ecc9a223645f95cf379d582b
```

[环境文件](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/environment.yml)指定 Python ≥ 3.8、PyTorch ≥ 1.13、torchvision 和 `pytorch-cuda=11.7`，通过 pip 安装 timm、diffusers、accelerate。部分依赖没有锁定版本。批量采样还需要 Python ≥ 3.9，因为它用到了 [BooleanOptionalAction](https://docs.python.org/3/library/argparse.html#argparse.BooleanOptionalAction)。

若只用 CPU，可按[上游说明](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/README.md#setup)在环境文件的副本中去掉 `pytorch-cuda`，创建环境时把 `-f` 指向副本。

```bash
conda env create -f environment.yml
conda activate DiT
python sample.py
```

如果本地没有缓存，首次运行需要联网获取 DiT-XL/2 权重和 VAE。终端进度条显示反向扩散步数。成功退出后打开当前目录的 **`sample.png`**，应有两行、每行四张。重跑会覆盖同名文件，若中途失败，旧图可能还在。检查文件修改时间是否属于本次运行。

- 默认分辨率为 256×256。要切换到另一组官方权重，可运行 `python sample.py --image-size 512 --seed 1`。
- [download.py](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/download.py#L15-L50) 把官方权重放到当前目录的 `pretrained_models/`。也可将官方 [256 权重](https://dl.fbaipublicfiles.com/DiT/models/DiT-XL-2-256x256.pt) 或 [512 权重](https://dl.fbaipublicfiles.com/DiT/models/DiT-XL-2-512x512.pt) 以原名放入该目录。`python download.py` 无命令行参数，会依次查找并加载两套权重，缺哪套就下载哪套。
- VAE 由 diffusers 从 `stabilityai/sd-vae-ft-ema` 或 `stabilityai/sd-vae-ft-mse` 加载，缓存位置由外部库决定。多进程共用空缓存时，可先用单进程按相同分辨率和 `--vae` 运行一次，避免并发下载。

想指定拼图的类别，可改 [class_labels](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample.py#L46-L47)，或在 [Colab](https://colab.research.google.com/github/facebookresearch/DiT/blob/main/run_DiT.ipynb) 中填写类别列表。脚本没有类别列表参数。Notebook 默认用 `ema` 解码，`sample.py` 默认用 `mse`。

## 训练与批量采样

以下命令在已激活环境的 DiT 仓库根目录执行。用单机启动，每个进程分配一张可见 GPU。`--nproc_per_node` 填实际使用的 GPU 数，单卡也要用 `torchrun` 启动。这两个入口依赖启动器设置的 `RANK`、`WORLD_SIZE`、`MASTER_ADDR` 和 `MASTER_PORT` 等[分布式环境变量](https://docs.pytorch.org/docs/2.8/elastic/run.html)。可在启动前用 `CUDA_VISIBLE_DEVICES` 限定可见设备。

### 从图片目录开始训练

把 `/path/to/imagenet/train` 换成训练集根目录。它的每个直接子目录对应一个类别，如 `train/n01440764/*.JPEG`。下面的例子假设有 1,000 类，用一张卡训练 DiT-S/4 一轮。

```bash
torchrun --standalone --nnodes=1 --nproc_per_node=1 train.py \
  --data-path /path/to/imagenet/train --model DiT-S/4 \
  --epochs 1 --global-batch-size 16 --log-every 100 --ckpt-every 10000
```

rank 0 会打印实验目录。总批量必须能被进程数整除，每个进程都要分到至少一整批图片才有更新。上例每 10,000 步保存一次，若数据较少，请调小 `--ckpt-every`。**训练结束不会额外保存最后一步。**

用自己训练的权重采样时，传入实际的检查点路径，保持模型、图像边长和类别数与训练一致。下面的命令假设上例在空的 `results/` 下运行，且已保存第 10,000 步。

```bash
python sample.py --model DiT-S/4 --image-size 256 --num-classes 1000 \
  --ckpt results/000-DiT-S-4/checkpoints/0010000.pt
```

只加载可信来源的文件。训练检查点含 `argparse.Namespace`。从 [PyTorch 2.6](https://docs.pytorch.org/docs/2.8/notes/serialization.html) 起，`torch.load` 默认限制可加载的类型，可能拒绝这个对象。若遇到 `Weights only load failed`，根据报错核对版本和文件来源。采样入口也接受单独保存的纯权重字典。

**自定义类别数有额外限制。** 两个采样脚本都把 CFG 的空标签写成了 `1000`。`sample.py` 还固定了八个类别。若训练的类别数不是 1,000，可用下面的批量入口，指定匹配的 `--ckpt`、`--model`、`--image-size` 和 `--num-classes`，并设 `--cfg-scale 1` 跳过空标签分支。要用引导则先核对[类别嵌入和采样端](CODE_STRUCTURE.md#改条件注入或引导方式)。

### 批量生成评测输入

下面用两张卡生成图片，每张卡每批两张，最终归档收录 10 张。将 `--sample-dir` 指向新目录，便于区分不同运行。使用单卡时把 `--nproc_per_node` 改为 `1`。

```bash
torchrun --standalone --nnodes=1 --nproc_per_node=2 sample_ddp.py \
  --sample-dir samples/demo --per-proc-batch-size 2 --num-fid-samples 10
```

rank 0 会打印 PNG 目录和实际采样总数。第一个进度条结束后还要等待打包，所有进程应能访问同一输出目录。若要准备 FID-50K 的输入，把 `--num-fid-samples` 改为 `50000`，同时更换输出目录。打包时 rank 0 先把图片全部读入内存，再堆叠成一个新数组，需为两份像素数据和额外开销预留主机内存。

本仓库只生成评测输入。计算指标时，按 [ADM 评测说明](https://github.com/openai/guided-diffusion/blob/main/evaluations/README.md) 在其 `evaluations/` 目录另行安装依赖，准备与数据集和分辨率匹配的参考批次。参考文件放在第一个参数，生成文件放在第二个。将下方路径换成实际位置。

```bash
python evaluator.py /path/to/reference.npz /path/to/generated.npz
```

## 检查产物

### 训练日志与检查点

在 rank 0 打印的实验目录里查找 `log.txt` 和 `checkpoints/`。目录名为 `<序号>-<模型名>`，序号按结果目录下 `glob("*")` 的匹配数生成，至少三位，模型名中的 `/` 换成 `-`。删过旧目录或并发启动时可能重名，宜分别指定 `--results-dir`。复用目录可能追加旧日志或覆盖同一步的检查点。

```bash
run=results/000-DiT-S-4
grep -E 'Beginning epoch|Train Loss|Saved checkpoint to|Done!' "$run/log.txt" | tail -n 12
ls -lh "$run/checkpoints/"
```

- `step` 从开始训练起累计，`Train Loss` 是一个日志窗口内的跨进程均值，`Train Steps/Sec` 是 rank 0 的计时结果。[数据流](DATA_FLOW.md#从日志或检查点反查训练状态)说明了窗口和参数更新的顺序。
- 对照本次运行的 `Saved checkpoint to` 记录，确认对应的 `<至少七位步号>.pt` 文件存在且非空。`model` 是训练权重，`ema` 是滑动平均权重，`opt` 是优化器状态，`args` 是启动参数。加载这个检查点时，采样脚本自动选取 `ema`。参数 `--vae ema` 只影响 VAE 的选择。
- 日志末尾的 `Done!` 和启动命令正常退出表示训练循环走完。即使没写过检查点，也可能看到 `Done!`。脚本没有续训参数，重新启动会从头训练。

### 批量 PNG 和 NPZ

在 `--sample-dir` 下寻找同名的目录与归档。上面的双卡示例会写到以下位置。

```text
samples/demo/
├── DiT-XL-2-pretrained-size-256-vae-ema-cfg-1.5-seed-0/
│   ├── 000000.png
│   ├── ...
│   └── 000011.png
└── DiT-XL-2-pretrained-size-256-vae-ema-cfg-1.5-seed-0.npz
```

指定自定义权重时，程序会从检查点文件名中去掉 `.pt`，用余下的名称替换 `pretrained`。目录名没有记录采样步数、进程数、每批张数、目标张数或 TF32 开关。重跑会从编号 0 开始覆盖，之前多出的文件会保留。中断后也不会从缺失的编号接着写。

看到 `Saved .npz file to` 和 `Done.` 后，检查命令是否正常退出，并核对本次文件时间。归档只有一个数组 `arr_0`，预期形状为 `[N, S, S, 3]`，类型为 `uint8`。其中 N 是目标张数，S 是图像边长，末维依次为 RGB。下面的例子只读数组头和文件大小，无需把整批图装入内存。检查其他批次时改路径、目标张数 `n` 和图像边长 `s`。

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

双卡示例应有编号连续的 12 个 PNG，归档只取前 10 张。要查看第 8 张，直接打开目录里的 `000007.png`。文件数可能多于目标张数，原因见[批量编号规则](DATA_FLOW.md#如何从数组下标找到原图和写入进程)。数组头和文件大小只能核对结构，不能证明每张图片内容都完好。

## 完整参数表

除训练的 `--data-path` 外均可省略。下表按 [train.py](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L253-L269)、[sample.py](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample.py#L71-L83) 和 [sample_ddp.py](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L149-L166) 的参数定义整理。三个入口都支持 `-h` / `--help`。脚本参数写在脚本名之后，覆盖各自的默认值。`environment.yml` 只配置软件环境，脚本不会从检查点的 `args` 恢复命令行参数。

### 三个入口共用

| 参数 | 类型或可选值 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `--model` | 字符串，见下方组合 | `DiT-XL/2` | 选择模型规模及潜空间块边长 |
| `--image-size` | 整数，`256`、`512` | `256` | 正方形图像边长，单位为像素 |
| `--num-classes` | 正整数 | `1000` | 真实类别数，不含空标签。训练时要与类别目录匹配 |
| `--vae` | `ema`、`mse` | 训练和批量采样为 `ema`，单进程采样为 `mse` | 选择 VAE，训练用编码器，采样用解码器 |

[模型注册表](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L365-L370) 包含 12 种组合。前缀为 `DiT-S`、`DiT-B`、`DiT-L`、`DiT-XL`，每个前缀都能接 `/2`、`/4` 或 `/8`。省略采样权重路径时只支持 `DiT-XL/2`、1,000 类和上述两种分辨率。

### 训练与批量采样共用

| 参数 | 类型 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `--global-seed` | 整数 | `0` | 各进程的 PyTorch 种子为 `global_seed × world_size + rank`。训练采样器用原始全局种子打乱图片 |

### 两个采样入口共用

| 参数 | 类型 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `--ckpt` | 路径字符串 | `None` | 默认按分辨率选官方文件。指定本地文件则加载对应权重。若与官方文件同名，传带目录的路径，如 `./DiT-XL-2-256x256.pt` |
| `--cfg-scale` | 浮点数 | 单进程 `4.0`，批量 `1.5` | 无分类器引导强度。批量入口要求 ≥ 1，等于 1 时只做条件预测。单进程入口始终构造两份输入 |
| `--num-sampling-steps` | 整数 | `250` | 每批反向扩散的步数。取 2 到 1,000，超过训练步数无法选步，仅一步时缺少所需的后验对数方差 |

### 仅 sample.py

| 参数 | 类型 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `--seed` | 整数 | `0` | 单进程 PyTorch 随机种子 |

### 仅 sample_ddp.py

| 参数 | 类型 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `--sample-dir` | 路径字符串 | `samples` | 存放 PNG 子目录及同名 NPZ 的父目录 |
| `--per-proc-batch-size` | 正整数 | `32` | 每个进程每批输出的图片数。启用 CFG 后模型输入批量翻倍 |
| `--num-fid-samples` | 正整数 | `50000` | 最终写入 NPZ 的图片数 |
| `--tf32` / `--no-tf32` | 布尔开关，不接值 | `True` | 允许或禁止 CUDA 矩阵乘法使用 TF32，可能影响浮点结果 |

### 仅 train.py

| 参数 | 类型 | 默认值 | 用途 |
| --- | --- | --- | --- |
| `--data-path` | 路径字符串 | **必填** | 包含各类别子目录的训练集根目录 |
| `--results-dir` | 路径字符串 | `results` | 实验目录的父目录 |
| `--epochs` | 整数 | `1400` | 训练轮数，每轮重新打乱数据 |
| `--global-batch-size` | 正整数 | `256` | 所有进程每步合计图片数，必须能被进程数整除 |
| `--num-workers` | 非负整数 | `4` | 每个进程的 DataLoader 工作进程数，0 表示在本进程加载 |
| `--log-every` | 正整数 | `100` | 每隔多少次参数更新记录一次损失与速度 |
| `--ckpt-every` | 正整数 | `50000` | 每隔多少次参数更新保存一次检查点 |

训练脚本固定使用 AdamW，学习率 `1e-4`，权重衰减为 0。训练和单进程采样均在脚本开头允许 CUDA 矩阵乘法和 cuDNN 使用 TF32。上述设置没有对应的命令行开关。若需更改扩散日程、EMA 衰减或引导通道，见[代码结构](CODE_STRUCTURE.md)。
