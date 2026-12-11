# research-repo-doc

让 agent 根据当前代码，为科研项目生成或更新文档。

## 默认生成哪些文档

| 文件 | 内容 |
| --- | --- |
| `README.md` | 概念层与方法层：研究什么，核心方法如何工作 |
| `docs/DATA_FLOW.md` | 数据流层：数据从哪里来、经过哪些处理、流向哪里，附流程示意图 |
| `docs/CODE_STRUCTURE.md` | 代码细节层：实验相关的目录、文件与模块职责 |
| `docs/USER.md` | 用户层：准备工作、启动命令、参数含义，以及产物位置、内容和验收方式 |

如果项目已有用途相同的文档，agent 会沿用它们，即使文件名与上表不同。生成的 README 会链接其他主文档，方便继续阅读。

## 安装

在 Linux/macOS 上使用，需要支持 skills 的 agent、Git 和 Python 3。

### npx 安装（推荐）

安装 Node.js 后，运行：

```bash
npx skills add xbky114/research-repo-doc --global
```

按提示选择你使用的 agent。`--global` 表示安装到当前用户的技能目录，供多个项目使用。只在一个项目中使用时，可在项目目录执行同一条命令，并去掉 `--global`。

### Git 安装

也可以将仓库克隆到 agent 的技能目录。以下以 `~/.agents/skills/` 为例；如果你的 agent 使用其他目录，请替换目标路径。

```bash
mkdir -p ~/.agents/skills
git clone https://github.com/xbky114/research-repo-doc.git ~/.agents/skills/research-repo-doc
```

如果目标目录已经安装了本技能，无需重复克隆。

安装完成后，重新加载 agent 的技能或开启新会话，确认它能找到 `research-repo-doc`。

## 使用

在科研项目目录中启动 agent，然后在对话中提出请求。下面的示例使用 `$技能名` 调用技能；如果你的 agent 使用其他方式，先按它支持的方式选择 `research-repo-doc`，再发送请求。

### 首次检查文档布局

```text
$research-repo-doc 初始化
```

agent 会检查现有文档，告诉你哪些可以复用、哪些需要补充，并记住四份主文档的位置。初始化只检查和登记，不改写正文。每个仓库只需初始化一次。

### 生成或更新文档

```text
$research-repo-doc 根据当前代码生成或更新文档
```

agent 会阅读代码，在登记的位置生成或更新文档，核对内容与实现是否一致，再润色面向用户的正文。如果尚未初始化，这条请求会先完成初始化，再继续写作。

代码变更后，再次发送同一条指令即可。

README、数据流文档和用户文档会根据语言使用 `humanizer` 或 `humanizer-zh` 润色。若缺少所需技能，agent 会尝试安装，因此可能需要 Node.js、`npx` 和网络连接；已有技能会直接复用。

## 指定路径、语言或更新范围

可以在请求中直接补充要求：

```text
$research-repo-doc 初始化，文档目录使用 documentation/，用户文档使用 documentation/GUIDE.md
```

```text
$research-repo-doc 更新文档，使用英文
```

```text
$research-repo-doc 只更新数据流文档
```

未指定语言时，沿用已有文档的主要语言；新文档参考本轮请求的语言。请求只涉及一份文档时，就只更新这一份。
