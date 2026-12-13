# DiT 代码结构

[研究概述](OVERVIEW.md) · [数据流](DATA_FLOW.md) · [使用指南](USER.md)

## 入口与依赖

下图覆盖训练、采样、权重加载和这几条路径实际调用的扩散模块。路径相对 DiT 仓库根目录。

```text
DiT/
├── environment.yml             Conda 环境与 pip 依赖
├── train.py                    分布式训练、EMA、日志与检查点
├── sample.py                   单进程按指定类别采样，保存拼图
├── sample_ddp.py               多进程随机抽类别、写 PNG、汇总 NPZ
├── run_DiT.ipynb               Colab 独立采样流程
├── download.py                 官方权重缓存与本地检查点读取
├── models.py                   模型注册表、条件嵌入、DiT 块与 CFG
└── diffusion/
    ├── __init__.py             create_diffusion 组装扩散过程
    ├── respace.py              选取时间步，映射回训练日程
    ├── gaussian_diffusion.py   加噪、损失、反向分布与采样循环
    └── diffusion_utils.py      变分项使用的 KL 与离散高斯对数似然
```

三个命令行入口都通过 `DiT_models[args.model]` 构造模型，通过 `create_diffusion` 构造扩散过程。训练把 DDP 包装后的模型传给 `training_losses`。采样把绑定方法传给 `p_sample_loop`，每个进程独立推理。[Notebook](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/run_DiT.ipynb) 直接创建 `DiT_XL_2`，其中的采样逻辑不会随 `sample.py` 自动更新。

## 改模型大小或图像分辨率

新增规格时从 [DiT_models](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L328-L370) 入手。注册表的键同时决定三个入口中 `--model` 的可选值。工厂函数接收入口传入的 `input_size` 和 `num_classes`，并指定深度、宽度、注意力头数和块边长。自动下载的模型限制在两个采样入口中另行检查。

- [DiT 构造函数](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L149-L180)接收潜变量边长。三个入口都用图像边长除以 8，且都限制了可选分辨率。改 VAE 时还要核对编码和解码的缩放常量、输入通道数，以及 `sample.py` 和 Notebook 创建噪声时写死的 4 个通道。
- [位置编码](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L274-L321)按正方形网格生成，宽度须能被 4 整除，注意力宽度还要能被头数整除。潜变量边长应能被块边长整除。[unpatchify](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L218-L231) 要求块数为完全平方数，实际返回 `[B, C, H, W]`，与函数注释中的通道位置不同。
- `pos_embed` 是不求梯度、随权重保存的参数。换分辨率可能改变它的长度，换块大小还会改变输入投影和输出层的形状。两个采样入口都直接调用 `load_state_dict`，没有插值或适配逻辑。

## 改条件注入或引导方式

[DiT.forward(x, t, y)](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L233-L248) 要求每个样本有一个时间步和一个类别编号。两个嵌入相加得到 `[B, D]` 的条件向量。`DiTBlock` 从中生成两组平移、缩放和门控参数，分别作用于注意力和 MLP。`FinalLayer` 只用平移和缩放。若替换条件分支，同步检查 [initialize_weights](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L182-L216) 中对调制层和最终投影的零初始化。

[LabelEmbedder](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L67-L94) 仅在 `dropout_prob > 0` 时给空标签多留一行，索引是 `num_classes`。训练入口调用 `model.train()` 启用随机丢标签，采样入口调用 `model.eval()` 关闭它。改成自定义类别时要同时核对以下调用方。

| 位置 | 需要保持的约定 |
| --- | --- |
| [sample.py](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample.py#L46-L65) | 固定的八个类号都要合法。空标签写死为 `1000`，总走 CFG 分支 |
| [sample_ddp.py](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L108-L131) | 条件标签按类别数抽样。只有引导强度大于 1 才拼接空标签，索引同样写死为 `1000` |
| [run_DiT.ipynb](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/run_DiT.ipynb) | 单独维护类别列表和空标签，直接调用带 CFG 的方法 |
| [forward_with_cfg](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/models.py#L250-L266) | 输入按有条件、无条件的顺序各占半批。保持返回批长不变，调用者在循环结束后再对半切分 |

当类别数小于 1,000 时，索引 `1000` 越界。大于 1,000 时，它会指向真实类别。改 CFG 覆盖的通道时，留意当前切片为 `:3`，方差通道必须与噪声通道分开处理。

## 改扩散目标或采样器

[create_diffusion](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/__init__.py#L10-L46) 默认选择 `EPSILON`、`LEARNED_RANGE` 和 `MSE`。模型与扩散模块各有一个独立的 `learn_sigma` 开关。默认都为真，输入 `C` 个通道就要输出 `2C` 个通道。若改用固定方差，需要同时改模型输出和扩散配置，并重新核对权重形状。

| 改动 | 调用链与约束 |
| --- | --- |
| 训练目标 | [training_losses](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L715-L787) 同时定义监督目标和两支输出的梯度路径。`train.py` 取返回字典中的 `loss` 对批次求均值，保留逐样本向量才方便增减损失项 |
| 预测量的含义 | [p_mean_variance](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L254-L332) 决定如何还原干净潜变量、计算反向均值和方差。若更改训练目标，这里和 CFG 中对预测通道的解释也要一致 |
| 时间步编号 | [SpacedDiffusion](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/respace.py#L73-L129) 包装训练和采样的模型调用。扩散系数按缩短后的索引查表，`_WrappedModel` 将索引映射回原始时间步后才调用模型。避免在模型内再次映射 |
| 采样算法 | 两个采样脚本和 Notebook 都调用 [p_sample_loop](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/diffusion/gaussian_diffusion.py#L419-L511)，显式传入 `device` 和 `clip_denoised=False`。它返回最后一步的 `sample` 张量。只改采样步数仍走同一条 DDPM 路径 |

## 改保存格式或分布式行为

[训练入口](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L139-L155)在 DDP 包装前复制 EMA 模型，包装后用 `model.module` 同步初始值。[update_ema](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L39-L49) 按参数名更新，包含冻结的 `pos_embed`，不遍历 buffer。新增带运行统计量的模块时要另行处理这些状态。

[保存端](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L232-L244)写入未加 DDP 前缀的模型权重。[读取端](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/download.py#L18-L29)对含 `ema` 的本地检查点只返回该字段，否则把整个对象作为权重字典。改字段名时同步修改读写两端。优化器状态虽然随检查点保存，训练入口没有恢复逻辑。

[训练](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/train.py#L116-L149)和[批量采样](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L53-L60)都以全局 rank 对本机可见 GPU 数取模来选设备。训练构造 DDP 时却传入 `device_ids=[rank]`，多机环境中的全局 rank 可能超出本机设备范围。单机按一进程一卡启动可使两处编号一致。

改批量输出时，[写图端](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L134-L146)和[打包端](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/sample_ddp.py#L28-L42)必须使用相同的编号和文件名格式。所有进程都要经过屏障，只有 rank 0 汇总。若各进程看不到同一目录，rank 0 会缺图。编号与数组对应关系见[数据流](DATA_FLOW.md#如何从数组下标找到原图和写入进程)。
