# 快速迭代自己的地图原型

GodotMBToolset 目前用于 Mount & Blade: Warband 地图。Godot 提供可视化编辑器，MapCore 保存真实场景，外部 agent 通过 MCP 编辑。它还不能接管任意普通 Godot 游戏项目。

## 用户故事与操作选择

| 我现在想做什么 | 操作 | 保留什么 |
| --- | --- | --- |
| 第一次编辑自己的模组地图 | 从 `--source` 创建命名项目 | 原始 SCO 只读，编辑进入新目录 |
| 明天继续今天的工作 | 打开同一个 `--project` | 已提交修改、撤销历史、当前需求和问题 |
| 保留当前几何，但推翻玩法方向 | 新目录加 `--fork-from` 和新 `--brief` | 已提交几何与历史；问题和旧需求不继承 |
| 连几何也不要，重新试一个方案 | 新目录加 `--source` 和新 `--brief` | 从源 SCO 重新开始，旧原型不变 |
| 让 agent 根据新方向工作 | 接入新目录的配置，先让 agent 阅读新任务书 | 每个原型独立的任务、连接和导出 |

把每次大方向变化保存成一个新原型，例如 `arena-v1`、`arena-v2`、`arena-v3`。不需要先删掉旧版本。分叉保留已提交的几何，也保留已有撤销历史；它不会复制尚未提交的预览。新任务书替代父原型的目标，但 agent 是否遵守要求仍由宿主控制。

## 准备环境

当前启动脚本面向 Linux，需要 Python 3、Bash、Bubblewrap、.NET SDK **8.0.428** 和 Godot **4.5.1 Mono**。可视化模式需要桌面显示；自动验收额外需要 `xvfb-run`。你需要自己提供合法安装的 Warband 模组和 `.sco` 文件；已编译模组也可以，不要求 Module System Python 源码。

脚本默认查找本机缓存。其他机器需提供实际工具路径，例如为下面各条命令追加：

```bash
--sdk "/path/to/dotnet-sdk-8.0.428" --godot "/path/to/Godot_v4.5.1-stable_mono_linux.x86_64"
```

也可以设置 `GMBT_DOTNET_SDK` 和 `GMBT_GODOT`。源场景最好保留在模组的 `SceneObj` 目录下，旁边的 `module.ini`、资源与纹理用于解析真实模型。

## 第一个自己的原型

在仓库根目录运行，用你自己的源路径替换示例：

```bash
bash tools/godot-map/run.sh \
  --project "$PWD/maps/arena-v1" \
  --source "/game/Modules/MyMod/SceneObj/scn_arena.sco" \
  --brief "32 人 Battle 地图；保留两队出生区，先试中央开阔交战区。"
```

这会创建指定目录并打开界面。启动输出显示项目目录和 `agent.mcp.json` 的位置。未指定 `--project` 的旧启动方式仍会创建 `.temp/` 下的演示项目；自己的作品应指定稳定目录。

选中一个 Prop，调整偏移并预览，确认后提交。先做一个小修改，再用撤销验证能恢复。不要把未解析资源的占位符当作真实模型。结构性增删对象（复制/删除 Prop）现在也能导出并通过暂存校验；首次完整流程仍建议先用 Prop 移动熟悉预览、提交与撤销。

再次打开时只需要同一个目录：

```bash
bash tools/godot-map/run.sh --project "$PWD/maps/arena-v1"
```

项目会记住源路径。原始文件移走后，仍可从项目内的只读快照恢复地图，但缺少的模组资源会以诊断信息或占位符显示。如果原始 SCO 内容发生变化，启动会明确拒绝静默切换来源。

## 像快速试播一样推翻原型

先关闭正在编辑该项目的 agent 连接，提交希望保留的修改。新方向保留几何时运行：

```bash
bash tools/godot-map/run.sh \
  --project "$PWD/maps/arena-v2" \
  --fork-from "$PWD/maps/arena-v1" \
  --brief "推翻中央开阔战场，改成两条侧翼路线；出生区保持不变。"
```

`arena-v1` 继续保留。`arena-v2` 从已提交状态开始，使用新任务书，不继承父原型的问题与回答。若要完全重新开始，创建 `arena-v3` 并使用 `--source`，而不是 `--fork-from`。已有目标目录不会被覆盖。

分别打开两个原型对比交战区、路线和导出结果，再决定继续哪个。当前对比是切换项目进行查看，并非自动评分或双窗口同步编辑。

## 让 agent 参与

每次准备项目会生成 `agent.mcp.json` 和 `AGENT_BRIEF.md`。按你的 MCP 客户端配置方式使用 JSON 中的服务配置，然后把新原型的任务书交给 agent。路径不同的客户端需要按该客户端格式导入；项目不会自动修改客户端设置。

可以给 agent 这段开场指令：

> 先阅读这个原型目录中的 AGENT_BRIEF.md，再读取场景与当前 revision。需求不明确时调用 ask_question，等待 read_questions 中出现回答后继续。先给出有界修改计划与预览，按我的要求确认后提交。导出后报告文件路径、验证结果与尚未完成的游戏实测。

编辑器的 **Agent 澄清问题** 面板点击刷新后可以回答或取消。回答只补充需求，不批准修改。宿主负责在回答后恢复 agent；取消、超时和未回答都不代表同意。

一个项目同时只能有一个写场景的 MCP 连接。持久 agent 连接占用项目期间，编辑器仍能通过独立问题连接回答，但要编辑场景或分叉，应先让 agent 释放连接。MCP 工具本身没有服务端的人类审批闸门，预览和确认要求需由宿主工作流执行。

没有桌面时可先准备项目和连接配置：

```bash
bash tools/godot-map/run.sh --project "$PWD/maps/arena-v2" --prepare-only
```

## 拿到交付物

在界面点击导出，查看项目目录内本次 `staging-*` 中的 `.sco`、导出记录和 `validation.json`。它是独立暂存结果，不会写回游戏安装目录。保留运行编号与场景版本，使用验证工具重查同一次导出。

文件重解析通过只证明导出检查通过。把选定结果放进独立测试模组，再在 Warband 中检查地图能否加载、双方出生点、步兵与骑兵路线、碰撞和导航。仓库已有样例的 G1–G5 记录不会自动替你的新原型完成实测。具体边界见[产品范围](product-scope.md)与[澄清流程](design/agent-clarification.md)。

> AI生成
