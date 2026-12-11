# 仓库记录用法

在初始化、查询既有布局或调整文档位置时阅读本文件。脚本只管理路径，不代替 agent 判断文档内容，也不会创建研究仓库的文档。

## 存储与仓库身份

默认记录保存在技能实际目录的 `state/repositories.json`；本技能安装于用户全局目录时，所有仓库共用这份用户级记录。第一次登记才创建它。不要把记录提交到研究仓库或作为技能模板分发。

仓库身份是解析符号链接后的绝对根目录路径。脚本用 `git rev-parse --show-toplevel` 找到工作区根；非 Git 项目使用传入的项目目录。同一仓库内的子目录和符号链接入口对应同一条记录；不同克隆和 worktree 使用独立记录，避免误用另一份工作区的布局。非 Git 项目必须一直传项目根目录。

文档目录和文档路径在仓库内时保存为相对根目录的路径；用户明确选择的仓库外路径保存为绝对路径。路径基于仓库根解析，不基于 shell 当前目录。各角色必须是不同文件，但文件可以暂未创建。

## 调用

以下命令中的 `/path/to/repository` 由实际仓库根目录替换。若技能装在其他位置，以实际脚本路径为准。

```bash
python3 ~/.agents/skills/research-repo-doc/scripts/repo_state.py get \
  --repo /path/to/repository
```

查询返回 `registered`、登记内容以及目录和文件的当前存在状态。没有记录是正常情况，查询不会创建状态目录。记录中的文件缺失可能表示尚未生成，也可能表示被移动，需结合实际文件检查。

确认定位后登记默认布局：

```bash
python3 ~/.agents/skills/research-repo-doc/scripts/repo_state.py register \
  --repo /path/to/repository
```

指定现有布局时显式传入路径，例如采用 `documentation/` 目录：

```bash
python3 ~/.agents/skills/research-repo-doc/scripts/repo_state.py register \
  --repo /path/to/repository \
  --docs-dir documentation \
  --doc1 README.md \
  --doc2 documentation/DATA_FLOW.md \
  --doc3 documentation/CODE_STRUCTURE.md \
  --doc4 documentation/USER.md
```

未指定 doc1 时用 `README.md`；未指定 doc2、doc3、doc4 时分别使用文档目录下的 `DATA_FLOW.md`、`CODE_STRUCTURE.md`、`USER.md`。如果改用 `--docs-dir documentation`，后三个默认路径跟随目录改变。

同一布局重复登记不会改变初始化时间。已有记录与新布局不同时脚本拒绝覆盖；核实这是用户选择或实际文件迁移后，传完整布局并加 `--replace` 更新。这个参数防止意外丢失路径映射，不要求每次更新都另向用户申请许可。读取到损坏的 JSON 或不支持的格式时会报错，不能静默重建覆盖。

查看全部记录：

```bash
python3 ~/.agents/skills/research-repo-doc/scripts/repo_state.py list
```

仓库被移动时，可从列表找到旧位置，确认它是同一个项目后沿用其相对路径，在新根目录登记。不能只凭相同目录名或 Git remote 自动合并记录。

## 记录字段与验证

顶层是 `version` 和 `repositories`。后者以规范化仓库根路径为键，每条记录包含：

- `initialized_at`：首次确定布局的 UTC 时间。
- `updated_at`：最后变更布局的 UTC 时间，不表示文档更新时间。
- `docs_dir`：文档存放目录。
- `documents`：含 `doc1`、`doc2`、`doc3`、`doc4` 的路径映射。

读取操作无写入。登记使用文件锁和临时文件替换，避免并发登记丢失其他仓库记录；脚本适用于带 `fcntl` 的 Linux/macOS Python 3 环境，不依赖第三方包。需要验证脚本时，在子命令前传 `--registry /tmp/.../repositories.json`，并使用临时项目目录，避免污染真实登记记录。
