# DiT 数据流

[研究概述](OVERVIEW.md) · [代码结构](CODE_STRUCTURE.md) · [使用指南](USER.md)

## 训练时，一张图如何变成一次参数更新

```mermaid
flowchart TD
    Data["按类别分目录的图片"] -->|ImageFolder| Load["DistributedSampler + DataLoader"]
    Load -->|裁剪、翻转、归一化| VAE["VAE.encode"]
    VAE -->|采样并乘 0.18215| Q["q_sample"]
    Noise["随机时间步 t 和高斯噪声"] -->|按 t 加噪| Q
    Load -->|类别 y| DiT["DiT.forward"]
    Q -->|带噪潜变量和 t| DiT
    DiT -->|噪声预测与方差参数| Loss["training_losses"]
    Loss -->|批内平均后反向传播| Opt["DDP + AdamW"]
    Loss -->|定期跨进程平均| Log["终端与 log.txt"]
    Opt -->|更新模型及 EMA| Ckpt["定期保存 .pt"]
```

设图像边长为 `S`，潜变量边长为 `L = S / 8`，每个进程每批有 `B` 张图。下文用 256 像素的图和 DiT-XL/2 举例，张量形状都包含批次维。

### 图像与标签在哪里分开

[训练入口](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L157-L206)用 `ImageFolder` 从类别子目录取得标签 `y`。[子目录名的排序](https://github.com/pytorch/vision/blob/main/torchvision/datasets/folder.py#L36-L47)决定类别编号。换数据集时要另存类别与编号的对应关系，检查点里没有这张表。

`center_crop_arr` 在短边至少为目标边长两倍时，反复把宽高减半，直到短边低于这个阈值。随后用双三次插值把短边调到 `S`，最后取中心正方形。随机水平翻转后，像素从 `[0, 1]` 映射到 `[-1, 1]`。只有图像进入 VAE，标签跟随同一批样本送入 DiT。

每轮开始时，`sampler.set_epoch(epoch)` 改变样本的打乱顺序。[分布式采样器](https://docs.pytorch.org/docs/2.8/data.html#torch.utils.data.distributed.DistributedSampler)在必要时重复部分索引，让各进程分到等长的序列。各进程的 `DataLoader` 再丢弃末尾不足一批的样本。若每个进程都凑不满一批，这一轮不会更新参数。

### 为什么输入四个通道，输出八个

| 位置 | 形状举例 | 每个元素代表什么 |
| --- | --- | --- |
| 预处理后 | `[B, 3, 256, 256]` | 归一化的 RGB 像素 |
| 编码后 | `[B, 4, 32, 32]` | 从 VAE 后验分布抽样，再乘 `0.18215` 得到的干净潜变量 |
| `q_sample` 后 | `[B, 4, 32, 32]` | 每张图在各自时间步的带噪潜变量 |
| `PatchEmbed` 后 | `[B, 256, 1152]` | 每个 2×2 潜空间块映射成一个向量，位置编码与它相加 |
| `FinalLayer` 后 | `[B, 256, 32]` | 每个块的 4 个位置各有 8 个输出值 |
| `unpatchify` 后 | `[B, 8, 32, 32]` | 前 4 个通道预测噪声，后 4 个通道决定反向过程的对数方差 |

训练脚本从 1,000 步的线性噪声日程中，为每张图均匀抽取一个时间步 `t`（0 到 999）。[q_sample](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L215-L230) 根据累计系数直接混合干净潜变量与噪声，一次就得到指定步的输入。`t = 0` 对应第一次加噪。训练时，[LabelEmbedder](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L67-L94) 以 0.1 的概率把类别换成空标签。时间与类别嵌入相加后调节每个 Transformer 块，序列长度保持不变。

[training_losses](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L715-L787) 为每个样本返回 `mse`、`vb` 和两者之和 `loss`。`mse` 比较预测噪声和实际加入的噪声。计算变分项 `vb` 时，代码对噪声预测调用 `detach()`，只让这项的梯度经方差分支回传。[扩散模块](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L285-L293)把方差分支的输出换算成权重，再对截断后的后验对数方差与当前步噪声方差的对数做加权求和。

### 从日志或检查点反查训练状态

[训练循环](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L183-L249)对批内 `loss` 求均值，反向传播时 DDP 同步梯度。每次 AdamW 更新后，指数移动平均模型按 `ema = 0.9999 × ema + 0.0001 × model` 更新。第一次训练前先用已同步的模型初始化 EMA。

- `Train Loss` 先在每个进程内按本次日志窗口求均值，再对所有进程求均值。`Train Steps/Sec` 使用 rank 0 自己的计时。日志不单列 `mse`、`vb`，结尾也不会补记不足一个窗口的平均值。
- 步号跨轮累加，日志与检查点各按自己的间隔写入。`.pt` 里的 `model` 和 `ema` 对应同一步更新后的两套权重。步号来自文件名，文件中另有优化器状态和启动参数。

## 采样时，权重和噪声如何变成图片

```mermaid
flowchart TD
    Input["高斯噪声和类别"] -->|初始化| Loop["p_sample_loop"]
    Loop -->|潜变量、时间步、标签| Model["DiT.forward 或 forward_with_cfg"]
    Weights["官方权重或本地检查点"] -->|find_model 加载权重| Model
    Model -->|预测噪声和方差参数| Step["p_sample"]
    Step -->|更新潜变量| Loop
    Step -->|末步取样，撤销缩放| Decode["VAE.decode"]
    Decode -->|sample.py 拼图| Grid["sample.png"]
    Decode -->|sample_ddp.py 逐张写入| PNG["带编号的 PNG"]
    PNG -->|rank 0 顺序读取前 N 张| NPZ["同名 .npz 中的 arr_0"]
```

[find_model](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/download.py#L18-L43) 遇到官方文件名会查找本地缓存，缺失时才下载。传入训练脚本保存的本地检查点时，它提取 `ema`。这里的 EMA 指 DiT 参数的指数移动平均。VAE 解码器可以独立选择。

### 一次反向扩散用哪一组条件

[单进程采样](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample.py#L46-L68)固定使用八个类别。[批量采样](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L108-L132)在每个进程内均匀抽取类别，允许重复。两者都从形状为 `[B, 4, L, L]` 的标准高斯噪声开始。

启用无分类器引导（CFG）时，程序把整批噪声复制一份，前半批配上真实类别，后半批配上空标签。每一步，[forward_with_cfg](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L250-L266) 都重新复制前半批的潜变量，让两组预测看到同一份输入。它按下式组合预测，再把结果复制到两半。

```text
引导后的噪声 = 无条件预测 + cfg_scale × (有条件预测 - 无条件预测)
```

**这里仅对前三个潜变量通道做引导。** 第四个噪声通道和四个方差通道保留各分支原值。循环结束后只解码前半批。`sample.py` 总走这条路径。`sample_ddp.py` 在 `cfg_scale = 1` 时只跑有条件分支，直接解码整批。

[SpacedDiffusion](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/respace.py#L65-L129) 从训练日程选取时间步，按累计信号保留比例重算相邻两步间的噪声强度。默认采样 250 步，循环索引从 249 降至 0，传给模型的时间步则从 999 降至 0。[p_sample](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L402-L417) 在最后一步停止添加随机噪声。中间预测只保留在内存里，最终潜变量除以 `0.18215` 后才进入 VAE。

### 如何从数组下标找到原图和写入进程

单进程用 `save_image` 按 `[-1, 1]` 归一化，每行四张。批量脚本计算 `127.5 × 像素值 + 128`，裁到 `[0, 255]`，将通道移到末维，转成 `uint8` 后逐张保存。

设进程数为 `W`，每个进程每批生成 `b` 张，目标张数为 `N`。从零开始数，第 `k` 批中进程 `r` 的第 `i` 张图片编号为 `k × W × b + i × W + r`。[写入逻辑](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L94-L145)会把最后一批补齐，实际写出 `ceil(N / (W × b)) × W × b` 张 PNG。所有进程完成写入后，rank 0 [按编号打包](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L28-L42)，只取前 `N` 张。

例如，用两张卡生成 10 张图，每张卡每批生成两张。磁盘上会有 `000000.png` 到 `000011.png`，数组只收录编号 0 到 9。`arr_0[7]` 来自 `000007.png`，由 rank 1 在第二批写出。文件里没有类别、随机种子或潜变量，无法仅凭数组下标还原当时的类别。

查看 [PNG、NPZ 和训练日志的检查方法](USER.md#检查产物)。
