# 仓库记录用法

在项目根目录执行命令。将 `state` 设为实际安装的脚本路径。脚本只管理布局和核对记录，不写项目文档、不执行项目代码。

## 布局查询与登记

初始化只需读到本节结束。按当前 Shell 选择一组命令查询记录。

**Bash**

```bash
state="$HOME/.agents/skills/research-repo-doc/scripts/repo_state.py"
python3 "$state" get --repo .
```

**PowerShell**

```powershell
$state = Join-Path $HOME ".agents/skills/research-repo-doc/scripts/repo_state.py"
py -3 "$state" get --repo .
```

在 PowerShell 中，将下文的 `python3 "$state"` 换成 `py -3 "$state"`。如果 Python 3 的命令是 `python`，可改用 `python "$state"`。

`registered` 表示是否登记。已登记时，`record` 给出映射，`layout` 给出目录和文件的当前状态。路径缺失时区分尚未生成和已迁移。查询不创建状态目录。

首次登记默认布局用 `python3 "$state" register --repo .`。自定义布局时，用 `--docs-dir` 指定文档目录，用 `--doc1` 到 `--doc4` 单独指定各文档路径。以下示例将文档目录登记为 `documentation`，用户指南路径登记为 `documentation/GUIDE.md`。

```bash
python3 "$state" register --repo . --docs-dir documentation --doc4 documentation/GUIDE.md
```

- 路径相对仓库根目录解析。`--docs-dir` 决定 doc2 到 doc4 的默认目录，doc1 默认是根目录的 `README.md`。四个路径必须不同，可提前登记计划新建的文件。用户明确指定的仓库外路径保存为绝对路径。
- 相同布局重复登记保留原有时间和基线。确认用户改选路径或文件已迁移后，传完整布局并加 `--replace`，旧同步基线随之失效。记录损坏或格式不受支持时保留原件，不静默重建。
- 记录按解析符号链接后的 Git 根目录区分，不同克隆和 worktree 独立。非 Git 项目始终传项目根目录。项目搬迁可用 `python3 "$state" list` 查旧记录，确认身份后在新位置登记。不能仅凭目录名或 remote 合并记录。

## 增量同步

写作前获取候选变更，保留这次返回的 `head`。

```bash
python3 "$state" changes --repo .
```

| `mode` | 如何处理 |
| --- | --- |
| `full` | 按授权范围重新核查当前入口。常见原因有无可用提交、旧记录缺基线、文档缺失、历史分叉或差异不可用 |
| `incremental` | 先筛选 `paths` 中与文档相关的路径，再读必要差异和当前定义。未跟踪目录按需展开 |

`paths` 包括 `base` 到 `head` 的提交差异、暂存和未暂存改动、未跟踪且未忽略的路径、上次同步时有本地改动的路径。最后一类能发现撤回的改动。重命名同时列出新旧路径。重复出现的路径核实无变化后无需改写。

必要时用 `git diff --no-ext-diff --no-textconv <base> -- <路径>` 看差异，以当前工作区为准。补核实际引用的忽略文件、仓库外文档和子模块接口。仅文档有改动时也要核对相关事实和链接。清单不足以判断影响或用户要求全量时，改用全面核查。

整仓同步成功后，确认四份文档都存在、四个角色均已核对（含确认无需改动的角色），且无遗漏的并发改动。将下方占位符替换为开始时保存的 `head`。可选的 `--languages` 按 doc1 到 doc4 顺序填写实际语言。

```bash
python3 "$state" mark-documented --repo . --head '<head>' --languages zh zh en zh
```

脚本会核对 HEAD。若 HEAD 或相关文件在核查期间变化，重新核查新增差异，不能直接换用结束时的 HEAD。没有可用提交时跳过登记。没有需要同步的变更时不必刷新时间。

## 记录存储与维护

默认记录位于技能目录的 `state/repositories.json`，首次登记时创建。不提交到研究仓库，也不随技能分发。顶层含 `version` 和按仓库根路径索引的 `repositories`。

| 字段 | 含义 |
| --- | --- |
| `docs_dir`、`documents` | 文档目录与四个角色的路径 |
| `initialized_at`、`updated_at` | 首次登记和最近一次布局变更的 UTC 时间 |
| `last_documented_commit`、`last_documented_at` | 上次整仓同步的提交和 UTC 时间 |
| `reviewed_worktree_paths` | 同步时有本地变动的路径，不含文件内容 |
| `document_languages` | 可选语言记录，用户要求和现有正文优先 |

旧记录可缺少同步字段。写入时，脚本用 Python 标准库对同目录下的 `repositories.json.lock` 加锁，Windows 使用 `msvcrt`，Unix 系统使用 `fcntl`。新记录写入临时文件后再替换原文件。测试时使用临时项目，并在子命令前传入 `--registry "<临时目录>/repositories.json"`，避免改动真实记录。
