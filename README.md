# research-repo-doc

**简体中文** · [English](README.en.md)

Agent 能在几轮对话内写完大量实验代码，但通常不会主动补全文档；靠一条临时 Prompt ，不仅每次都要重新组织要求，还容易漏掉你关心的关键维度或格式混乱。

research-repo-doc 将“补文档”封装为一轮开发结束后的低成本固定动作：一条指令即可稳定生成四份结构统一的文档（启动与验收指南、核心方法、数据流、代码架构），并支持随代码增量同步、差异审计及按需润色，让你在 AI 批量交付后依然能准确掌控实验。

## 运行示例

用gpt-6.3-astra为 facebookresearch/DiT（Diffusion Transformers 官方实现）撰写文档。

中文版见 [`examples/DiT-docs/zh/`](examples/DiT-docs/zh/)，英文版见 [`examples/DiT-docs/en/`](examples/DiT-docs/en/)。

**图 1**　[用户指南](examples/DiT-docs/zh/USER.md#完整参数表)中的参数表节选，列出了 `sample_ddp.py` 专有参数的类型、默认值和用途。

![DiT 批量采样脚本的参数说明](assets/USER.png)

**图 2**　[数据流文档](examples/DiT-docs/zh/DATA_FLOW.md)中的训练流程图，展示图像和类别标签如何参与模型更新，以及日志和检查点如何写入。

<p align="center">
  <img src="assets/DATA_FLOW.png" width="250" alt="DiT 训练流程，从读取图片和类别标签到计算损失、更新模型并保存检查点">
</p>

## 安装

需要 Python 3 和支持 Skills 的编程 Agent。增量更新还需要 Git。

如果已安装 Node.js，在项目目录运行以下命令，按提示选择 Agent。

```bash
npx skills add xbky114/research-repo-doc
```

<details>
<summary>用 Git 手动安装</summary>

在 Bash 或 PowerShell 中运行以下命令，将仓库克隆到 Agent 的技能目录。如果你的 Agent 使用其他目录，请替换下方的 `$HOME/.agents/skills/`。

```bash
git clone https://github.com/xbky114/research-repo-doc.git "$HOME/.agents/skills/research-repo-doc"
```

</details>

安装后，重新加载技能或开启新对话。

## 使用方法

在科研项目根目录启动 Agent。以下指令直接发到对话里，支持中文和英文。

### 1. 初始化文档布局

首次生成或同步时会自动初始化。想先确认四份文档的位置，可以单独初始化一次。

```text
$research-repo-doc 初始化
```

初始化后，你会看到四份文档各自的路径，以及哪些文件可以沿用、哪些还需要新建。这一步不会创建或改写项目文件。

### 2. 生成文档

一轮开发结束后，发送以下指令。

```text
$research-repo-doc 根据当前代码生成或更新文档
```

Agent 会补齐四份文档，并在 README 中加入指向其余三份文档的链接。如果首次使用时直接发送这条指令，Agent 会先自动完成初始化，再继续生成文档。

你可以在请求中指定文档语言。

### 3. 更新文档

- 只想更新**某份文档或某个章节**时，在请求里指明范围即可，其余内容保持不变。
- 想重新核对并更新**全部四份文档**时，发送 `$research-repo-doc 全量同步`，让 Agent 补齐遗漏，修正与当前代码不符的说明。

### 4. 按需润色

可以在更新时要求润色，也可以单独指定已有文档或段落。例如，以下两条指令都能触发润色。

```text
$research-repo-doc 更新文档并润色
$research-repo-doc 把用户指南的启动说明写得自然一点
```

中文用 `humanizer-zh`，英文用 `humanizer`。

### 5. 审计文档与代码的差异

```text
$research-repo-doc 审计
$research-repo-doc 看看这四份文档跟现在的代码有哪些地方对不上
```

两种说法都会逐份核对文档与当前工作区的源码和生效配置，即使上次同步后没有 Git 改动。你会在对话中看到问题所在的文档段落、代码依据、影响、修改建议和无法核实的部分。也可以指定只审计某一份文档。

审计默认只读，不改文件或同步记录。需要直接修正文档时，发送 `$research-repo-doc 审计并修复文档`。


## 为什么写这个 Skill

以下四类常见问题，决定了这个 Skill 为什么将文档拆分为四个独立文件：

### 1. 缺乏清晰的实验启动与验收指南

> "For Every Result, Keep Track of How It Was Produced."
>
> Geir Kjetil Sandve et al., [Ten Simple Rules for Reproducible Computational Research](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1003285), Rule 1

Agent 交付代码后，实验脚本的启动命令往往散落在对话记录里，参数的定义与默认值则分散在源码各处。等自己实际运行实验时，还得重新翻找拼凑。

该 Skill 会生成详尽的用户指南，涵盖环境依赖、启动命令、完整参数说明，以及实验产物的验收标准。

### 2. 难以核对代码是否按设想工作

> "The greatest value of a picture is when it forces us to notice what we never expected to see."
>
> John W. Tukey, [Exploratory Data Analysis](https://rewberl.github.io/nr592/resources/tukey1977preface.pdf#page=2)

复杂实验通常依赖分散在多处的输入与常量，并伴随复杂的数据流转。

该 Skill 会将数据流独立成篇，并附带一张清晰的流程图。数据流比源码抽象一层，保留了从输入到输出的关键变换，剥离了底层实现细节——既能让用户在不陷入代码的前提下掌控全局，也能让 Agent 沿着同一条链路快速定位对应源码。

### 3. 切换对话后，Agent 需要重新熟悉项目

> "It’s harder to read code than to write it."
>
> Joel Spolsky, [Things You Should Never Do, Part I](https://www.joelonsoftware.com/2000/04/06/things-you-should-never-do-part-i/)

这份文档的定位类似 `AGENTS.md`，专注于记录代码库的模块职责、调用关系与接口约束。切换新对话时，下一个 Agent 只需阅读该文档即可上手，不必全量扫描代码细节。

### 4. README 信息混杂

> "…a wealth of information creates a poverty of attention…"
>
> Herbert A. Simon, [Designing Organizations for an Information-Rich World](https://gwern.net/doc/design/1971-simon.pdf#page=4)

Agent 自动生成的 README 往往把研究思路、实现细节和启动命令混作一谈。实际上，日后接手或阅读仓库的人最需要优先了解的，是这个项目**研究什么问题**以及**采用什么核心方法**。

该 Skill 仅将研究问题与方法论写入 `README.md`，把工程细节拆分到上述三份专项文档中，并在 README （和AGENTS.md，如果存在） 中提供索引链接。

### 五个层级，四份文档

概念层与方法层合并写入 `README.md`，便于读者直接判断实验设计能否回答研究问题；其余三份文档按角色与职责拆分，由 README 统一索引。

| 层级 | 写给谁 | 内容 | 默认路径 |
| --- | --- | --- | --- |
| 概念层 | 用户 | 研究对象、问题与目标 | `README.md` |
| 方法层 | 用户 | 方法原理、关键步骤与评价思路 | `README.md` |
| 数据流层 | 用户和 Agent | 从输入到输出的流程图、关键变换与字段来源 | `docs/DATA_FLOW.md` |
| 代码细节层 | Agent | 核心模块、修改位置、调用关系与接口约束 | `docs/CODE_STRUCTURE.md` |
| 用户层 | 用户 | 启动命令、完整参数表与输出验收 | `docs/USER.md` |

