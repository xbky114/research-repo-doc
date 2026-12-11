# research-repo-doc

在 Codex 中为科研代码库创建和维护文档，按研究目标、核心方法、数据流、代码结构和实验使用说明组织内容。

## 安装

将本仓库克隆到当前用户的技能目录：

```bash
mkdir -p ~/.agents/skills
git clone https://github.com/xbky114/research-repo-doc.git ~/.agents/skills/research-repo-doc
```

如果该目录已经安装了本技能，无需重复克隆。私有仓库需要相应的 GitHub 访问权限。

运行环境需要 Git 和 Python 3；仓库记录脚本支持 Linux/macOS。安装后开启新的 Codex 会话，在技能列表中确认可以找到 `research-repo-doc`。

## 使用

在需要整理文档的科研项目目录中打开 Codex，然后在对话中输入以下指令。它们是发给 agent 的请求，不是终端命令。

### 首次检查文档布局

```text
$research-repo-doc 初始化
```

agent 会检查现有文档，报告哪些可以复用、哪些需要补充，并记录四份主文档的位置。初始化只确定布局，不创建或重写文档正文。每个仓库只需登记一次，后续调用会复用记录。

### 生成或更新文档

```text
$research-repo-doc 根据当前代码生成或更新文档
```

agent 会阅读代码，在登记的位置补齐或更新文档，检查内容与实现是否一致，再润色面向用户的正文。如果尚未初始化，这条指令会先完成初始化，再继续写作。

代码变更后，再次发送同一条指令即可。

## 默认生成哪些文档

| 文件 | 内容 |
| --- | --- |
| `README.md` | 概念层与方法层：研究什么，核心方法如何工作 |
| `docs/DATA_FLOW.md` | 数据流层：数据从哪里来、经过哪些处理、流向哪里，附流程示意图 |
| `docs/CODE_STRUCTURE.md` | 代码细节层：实验相关的目录、文件与模块职责 |
| `docs/USER.md` | 用户层：准备工作、启动命令、参数含义，以及产物位置、内容和验收方式 |

已有同类文档会按内容复用，不要求文件名与默认值一致。README 末尾会链接其他主文档，方便继续阅读。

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

未指定语言时，沿用现有文档的主要语言；新文档参考本轮请求的语言。只指定某一份文档时，更新范围会限制在该文档。

## 润色与仓库记录

README、数据流文档和用户文档会根据正文语言使用 `humanizer` 或 `humanizer-zh` 润色。缺少所需技能时，agent 会尝试安装，因此首次安装依赖可能需要 Node.js、`npx` 和网络连接。已有技能直接复用。

每个仓库的文档位置保存在技能目录的 `state/repositories.json`。这份记录留在本机，已通过 `.gitignore` 排除，不会随技能提交到 Git。日常使用不需要手动编辑；修改文档位置时，在请求中说明即可。

详细规则见 [SKILL.md](SKILL.md)，记录管理方式见 [仓库记录用法](references/repository-state.md)。
