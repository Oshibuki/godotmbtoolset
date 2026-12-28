# GodotMBToolset 会话交接

## 1. 当前总目标与验收标准

目标是人和 Agent 共用一个模型，导入 Native 多人 Battle 地图，预览并提交物件移动，撤销恢复哈希，再提交并隔离导出。G1 重新解析，G2 战团加载，G3 开局和双方出生，首个里程碑 G4 要有隔离 Windows x64 专服和真人路线、地形、碰撞验收。发布 G5 要 Native 和 WSE2 均通过并由真人完成 Battle、评价平衡。Q1 至 Q61 和 ADR 0001、0002 已确认，勿重做访谈。

## 2. 已完成改动清单

- 工作分支是 chore/compatibility-spike-baseline。保留原有未跟踪文件和 README 修改。没有暂存、提交、推送或写入 GitHub Issues。并行修改本工作区的另一进程已由用户关闭，最新改动已整合并复测。
- `AGENTS.md` 的 GitHub access 和 `docs/agents/issue-tracker.md` 禁止直接或间接运行 GitHub CLI，包括探测版本。用连接器或 HTTPS。`tools/compatibility_probe.py` 的 COMMANDS、github_get 已移除 CLI 探测及回退，避免输出机器路径和 HTTP 错误正文。`docs/evidence/community-godot-mcp-baseline.json` 保留历史提交与发布记录，去除旧 CLI 记录和路径。`.gitignore` 忽略 Python 缓存。
- `tools/compatibility/prepare.sh` 固定六个压缩包 URL 和 SHA-256。`tools/compatibility/Spike.csproj`、`tools/compatibility/packages.lock.json`、`tools/compatibility/package.json`、`tools/compatibility/package-lock.json` 固定 SDK、NuGet 与 npm 依赖。`tools/compatibility/run.sh` 和 `tools/compatibility/inside.sh` 在 Bubblewrap、Xvfb 里构建并运行一次性工程。`tools/compatibility/client.py` 的 start、connect、rpc、call、read 驱动三套实际服务、截图、游戏和断线重读。
- `tools/compatibility/fixture/project.godot`、`tools/compatibility/fixture/Main.tscn`、`tools/compatibility/fixture/Main.cs` 的 _Ready、_Input 提供固定 revision 7、wall-17 和空格反馈。
- `docs/evidence/community-godot-mcp-linux.json` 记录实测。`docs/design/community-godot-mcp-adapter.md` 包含矩阵、复跑方法、事务和视觉证据边界。`docs/product-scope.md` 补齐存储、保真及 G1 至 G5。`README.md` 连接复跑入口。`todo.md` 更新进度。

- 本轮更新 `tools/compatibility/client.py` 的 rpc、read、wait_for_editor、wait_log、run_np、run_sat、run_ivan。探测重试使用独立 RPC ID，取证编号固定。`tools/compatibility/check.py` 的 check、check_extension、check_saved_scene、Run.png 可重放编号响应。旧版 NP 记录不含扩展，报告 null。`tools/compatibility/run.sh` 在隔离执行结束后调用检查器，`tools/compatibility/inside.sh` 仅在 NP 工程加入扩展。
- `tools/compatibility/fixture/MCPToolkitSpikeExtension.gd` 注册只读 spike_fixture_state。`tools/compatibility/direct_np_client.mjs` 的 request、readState 在隔离回环上直连同一扩展。仅保存状态与过期错误。两条路径都在通用 MCP 工具移动物件后读取，没有通过直连修改物件。
- `tools/compatibility/prepare-desktop.sh` 校验额外的 .NET 模板与 Linux 运行包。`tools/compatibility/fixture/export_presets.cfg` 与 `tools/compatibility/desktop.sh` 在临时目录生成 Spike.sln，导出 Linux/X11 release，第二个 Bubblewrap 环境只读挂载发布目录。`tools/compatibility/capture.gd` 的 capture、`tools/compatibility/desktop.py` 的 drive 和 verify 记录空格前后图像与元数据并校验像素位置。已更新 README、设计文档、Linux JSON 和 todo。

- 本轮断线恢复使用 `tools/compatibility/run.sh` 和 `tools/compatibility/inside.sh` 的 `--recovery`，`tools/compatibility/client.py` 的 move、save、interrupt_projection、observe_projection、headless_control。新增 `tools/compatibility/recovery.gd` 的 _process，仅在第二次移动时把夹具的内存 revision 标为 8，记录每次变化和进程号，加载时没有修复逻辑。`tools/compatibility/fixture/Main.cs` 的 _Ready 在显式标志下运行临时 Headless 移动。`tools/compatibility/check.py` 的 check_disconnect 和 check_recovery 比对原始响应、进程、状态、文件字节和 Headless 输出。
- 本轮桌面测试扩展 `tools/compatibility/desktop.sh`、`tools/compatibility/desktop.py` 的 drive、wait_for_frame、export_profile、check_runtime、verify 和 `tools/compatibility/capture.gd` 的 _ready、capture。新增 `tools/compatibility/IvanProbe.cs` 的 ReadRuntime，`tools/compatibility/IvanRuntime.cs` 的 _Ready、SpikeRuntimeTools.ReadState 和 `tools/compatibility/ivan_runtime.py` 的 read_state、verify_state、verify。仅 ivan-runtime 在发布端启用本机服务器并注册一个只读工具，复用 client.py 的 HTTP 客户端。README.md、docs/design/community-godot-mcp-adapter.md、docs/evidence/community-godot-mcp-linux.json 和 todo.md 已同步。本轮没有暂存、提交、推送、写入 Issues 或修改正式 MOD。
- 本轮新增 `tools/compatibility/transaction_probe.cs`、`transaction-probe.csproj`、`transaction.sh` 和 `transaction_check.py`。纯 C# 夹具以 `SceneContent`、`SceneState`、独立 `Projection`、journal 和事务状态机记录连接投影中断、显式 Headless 提交和 LIFO 撤销。内容哈希排除 revision。中断只重建投影，不写 journal。Headless 提交前进 revision，撤销恢复 before-state 内容哈希并再次前进 revision。
- 本轮新增 `docs/evidence/transaction-boundary.json`，并同步 `README.md`、`docs/design/community-godot-mcp-adapter.md` 与 `todo.md`。文档明确这只是 engine-independent fixture，不是正式地图核心、Godot 投影、`.sco` 或 Native/WSE2 验收。
- 本阶段新增 `tools/compatibility/visual_evidence.gd`、`tools/compatibility/visual_evidence.py` 和 `tools/compatibility/visual_evidence.sh`。隔离 Godot/Xvfb 场景捕获 `overview`、`team-a`、`route` 三帧，写入组 revision、相机、world bounds、稳定 object IDs、可见集合、中心射线遮挡见证、像素样本、日志和警告。校验器要求可见像素匹配物件颜色、遮挡像素匹配阻挡物颜色，并保持帧与组 revision 一致。
- 新增 `docs/evidence/grouped-visual-evidence.json`，同步 `README.md`、`docs/design/community-godot-mcp-adapter.md` 和 `todo.md`。证据摘要固定三张 PNG 的 SHA-256 和四类负例，PNG 原始文件仍只留专用缓存。

## 3. 已运行验证与真实结果

- `python3 -B tools/compatibility_probe.py --offline` 检查本地能力，跳过远程。在线探针三个元数据请求都是 HTTP 403，原因为 API rate limit exceeded。沿用早前基线的三个提交，直接下载源码，检查许可。NPGameDev 的 MIT 只覆盖代码，不含品牌。
- `bash tools/compatibility/prepare.sh` 通过全部六个 SHA-256、npm ci 和锁定 NuGet 恢复。Linux x86_64，Godot 4.5.1 .NET、SDK 8.0.428、Node 24.18.0。系统 PATH 无 Godot 或 dotnet，工具链在专用缓存内。
- 分别执行 `bash tools/compatibility/run.sh np`、`bash tools/compatibility/run.sh sat`、`bash tools/compatibility/run.sh ivan`。最终复跑三组均读回移动、保存后的 ID 与 revision、PNG 和重启后的坐标。两套 Node 桥均读回输入后的坐标，sat 还完成冻结和两帧步进。
- 首轮断线读分别为 DISCONNECTED、Not connected to Godot、TimeoutError。Ivan 的 game-run 能回读保存的 ID 和位置，交互输入未测。sat 的 MCP 日志出现 BadWindow，游戏输出在编辑器进程日志可见。初版收尾发生 subprocess.TimeoutExpired，已增加仅强制结束本次测试子进程的兜底。截图缺完整证据元数据，未验证领域回滚。
- `bash -n` 及 `git diff --check` 已执行。真实 Steam 目录只读清点发现 20 个 Native 多人场景、战团和 WSE2 可执行文件。未运行游戏、未修改 MOD。没有可用的已启动 Windows 测试环境，战团 G1 至 G5 均未测。

- 本轮执行 `bash tools/compatibility/run.sh np`、`bash tools/compatibility/run.sh sat`、`bash tools/compatibility/run.sh ivan`。最终目录为 np.yzrjyOrK、sat.Ipb0dsgp、ivan.uYPeWS84。三组新旧记录均由 `python3 -BO tools/compatibility/check.py 候选名 运行目录` 重放通过，三张 PNG 分别与旧记录哈希相同。NP 的 MCP 与直连都拒绝 revision 6，返回 STALE_REVISION，revision 7 都读回 wall-17 位置 (1, 0, 0)。编辑器日志仍有 Unreferenced static string，两组 Node 有 BadWindow 和 ERR_CANT_OPEN，NP 有 Do not use progress dialog。未证明编辑器完全干净退出。
- `bash tools/compatibility/prepare-desktop.sh`、`bash tools/compatibility/desktop.sh plain`、`bash tools/compatibility/desktop.sh np` 均通过。最终目录为 desktop.CfXrDGVC 和 desktop.EbBrt3Qp，可用 `python3 -BO tools/compatibility/desktop.py 运行目录` 重放。两组图像哈希逐帧一致，墙由 (0, 0, 0) 移至 (0, 1, 0)。启用 NP 时构建日志确认发现扩展，但发布程序内扩展资源与 MCPRuntimeServer 节点均不存在。输入使用隔离 Xvfb 中的 xdotool。不是实测战团地图。
- 反例测试在专用缓存临时副本上执行。缺失响应、坐标篡改、错误 PNG、断线或重启证据不符、桌面 revision、对象边界、插件状态与哈希异常均被拒绝。Ruff 检查、Node 语法检查、逐个 Bash 脚本语法检查和 git diff --check 通过。未发现已运行的隔离 Windows x64 来宾系统。

- 本轮运行 `bash tools/compatibility/run.sh 候选名 --recovery`。最终缓存目录为 np.oCA8YCoz、sat.Fa65RGkU、ivan.l7EkXOkV。重放命令为 `python3 -BO tools/compatibility/check.py 候选名 目录 --recovery`。已保存 (1, 0, 0) 和 revision 7，未保存 (2, 0, 0) 和 revision 8。中止后分别为 DISCONNECTED、Not connected to Godot、TimeoutError。独立无插件 Godot Headless 对照能读 7 并临时移动至 8。重启后全部恢复 wall-17、(1, 0, 0) 和 revision 7，四份场景字节一致。首次对照出现 `invalid UID`，复制 uid_cache.bin 后消失。编辑器仍有 `Unreferenced static string`。三组原版编辑器记录只做离线回放，没有重跑 NP 直连对比。每个候选 11 个恢复反例均被拒绝。
- 本轮运行 `bash tools/compatibility/desktop.sh 配置名`，最终 plain 为 desktop.AxXsTnOr，np 为 desktop.ELiAcC1w，sat 为 desktop.h5cO4Rbj，ivan 为 desktop.ehcKF10a，ivan-runtime 为 desktop.VME6vppG。`python3 -BO tools/compatibility/desktop.py 目录 配置名` 五组全部通过，图像与像素边界逐帧相同。sat 有脚本与节点，但 EngineDebugger 未激活。Ivan 默认有 Initialize、无调度器，显式启用后仅有 spike-fixture-state，空格前后 MCP 各读到 revision 7、wall-17 与 (0, 0, 0)、(0, 1, 0)。输入来自 xdotool。两帧共 10 个读取反例均被拒绝。V-Sync 不可用，Ivan 有 `DisconnectImmediate called but already disposed, ignored.`，早先一次导出卸载时报 `_EDITOR_GET`，严格检查仍拒绝该记录。
- `uvx --offline ruff check tools/compatibility/*.py`、各脚本 bash -n、Node --check 和 git diff --check 通过。扩大 Ruff 范围至未改动的 `tools/compatibility_probe.py` 会报 `EXE001`、`I001`、`UP017`，保留原状。未发现已运行的隔离 Windows 来宾，没有启动关机的虚拟机。没有做战团 G1 至 G5 验收。
- 本轮执行 `bash tools/compatibility/transaction.sh`，隔离目录为 `/home/chjlxxc/.cache/godotmbtoolset/spike-451/transaction.xdpliwPg`。Bubblewrap 内的 .NET 8.0.428 restore/build 通过，纯 C# 程序写出七个事件和三条 journal。`python3 -B tools/compatibility/transaction_check.py` 重放通过，确认连接投影中断时 revision 7、初始哈希和零 journal 不变并重建投影，两个 Headless 提交得到 revision 8、9，撤销恢复第二次提交前哈希并得到 revision 10。复制证据后篡改一次提交位置，检查器按 `headless_commit canonical content hash` 拒绝。`bash -n tools/compatibility/transaction.sh`、`py_compile`、`uvx --offline ruff check tools/compatibility/transaction_check.py` 和 `git diff --check` 通过。
- 本阶段执行 `bash tools/compatibility/visual_evidence.sh`，最终目录为 `/home/chjlxxc/.cache/godotmbtoolset/spike-451/visual.IIr8OlpY`。Godot 4.5.1 .NET 在隔离 Xvfb 中实际写出三张 640x360 PNG 和对应 JSON。正向 `python3 -B tools/compatibility/visual_evidence.py .../evidence` 通过。四个复制目录分别拒绝 stale-revision、missing-id、occlusion 见证缺失和损坏 PNG。重放结果记录 overview 中 `route-03`、`cover-22` 被 `wall-17` 挡住，team-a 中 `spawn-b` 被挡住，route 中 `spawn-a` 被 `wall-17`、`route-03` 被 `cover-22` 挡住，`cover-22` 从 team-a 可见。`bash -n`、`py_compile`、离线 Ruff 和 `git diff --check` 通过。
- 本会话接手后重放 `python3 -B tools/compatibility/visual_evidence.py /home/chjlxxc/.cache/godotmbtoolset/spike-451/visual.IIr8OlpY/evidence` 通过，仍得到 revision 7、三帧和相同 PNG 哈希。`bash -n tools/compatibility/*.sh`、Python 编译、Node 语法检查、聚焦 Ruff（排除未改动的 `tools/compatibility_probe.py`）和 `git diff --check` 通过。扩大 Ruff 到探针仍按既有结果报 `EXE001`、`I001`、`UP017`，未修改该历史文件。`virsh list --all` 返回空列表，未找到 Windows、Wine、PowerShell、Godot 或运行中的 Warband/WSE2 进程，因此 G4/G5 仍为 NOT VERIFIED。

## 4. 未完成事项与下一步第一条指令

1. 已从根目录完整阅读关键文件并保留工作区和专用缓存。

   ```bash
   cat AGENTS.md README.md GLOSSARY.md docs/agents/*.md docs/adr/*.md docs/product-scope.md docs/design/community-godot-mcp-adapter.md docs/evidence/*.json tools/compatibility_probe.py tools/compatibility/*.{sh,py,mjs,gd,cs,csproj,json} tools/compatibility/fixture/* .gitignore todo.md && git status --short --untracked-files=all
   ```

2. 事务边界实验、独立证据和正负重放检查已完成。不要重复已有的三组恢复、五组导出或 NP 只读对比。
3. 成组视觉证据、遮挡与过期证据校验已完成。**用户已更新验收方向（2026-12-28）：不再等待 Windows x64 来宾，改用本机 Steam 版 Warband / WSE2 通过 Wine 验收。** 已确认本机存在 `/home/chjlxxc/.steam/steam/steamapps/common/MountBlade Warband/`（含 `mb_warband.exe`、`mb_warband_wse2.exe`、`mb_warband_wse2_x64.exe`、`mb_warband_wse2_dedicated*.exe`、`wse2_launcher.exe`、`Native_WSE2.bat`、20 个 Native 多人场景、WSE2 SDK）以及 Wine 11.0 (`/opt/deepin-wine11-stable/bin/wine`)、Wine 10.14、deepin-wine-staging 与 Steam Proton 11.0 / 8.0 / Experimental。下一步：在隔离的 Wine prefix（放专用缓存 `~/.cache/godotmbtoolset/spike-451`，只读挂载 Steam 游戏目录或按需复制最小模块，只开放回环地址）中实际启动 Native 与 WSE2 的多人 Battle 场景，记录可重放的启动、加载、开局、双方出生、联机/专服与截图证据，再做 G1 至 G5 验收。不要重复已有的三组恢复、五组导出、NP 只读对比和视觉证据重放。证据充分后再写选型 ADR 和安排 GitHub Issues。新会话第一条可执行命令是 `git status --short --untracked-files=all && /opt/deepin-wine11-stable/bin/wine --version`。

## 5. 关键约束与已排雷结论

- 严禁运行 `gh`，包括间接调用。严禁把凭据、真实工程或私有数据带进测试和交接。原始日志与工具链只留在本机专用缓存 `~/.cache/godotmbtoolset/spike-451`。运行时只开放回环地址。Ivan 强制 Custom，NP 关闭更新检查。不要启动已有的关机虚拟机或操作正式 MOD。
- 纯 C# 核心是权威。公开入口只有领域 MCP，投影可重建。preview、commit 检查 revision，撤销恢复哈希且 revision 前进。已连接的投影失败取消提交，显式 Headless 跳过投影。人类接管时拒绝 Agent 写入。存储、校验、渲染证据及验收细节见上述文档。
- satelliteoflove 要使用 dist/cli.js 启动。NP 使用 discover_tools 激活 runtime_advanced 后调用 runtime_get_node_state。Ivan RQL 向量用列表，GetMeta 不能当普通函数使用。所有候选都要显式保存再比较。仅进程退出码和工具列表不能证明兼容性。
- NP 的扩展返回扁平字段，握手版本为 4.5.1，扩展组需 discover_tools 激活 spike_extension。桌面导出必须生成 Spike.sln，否则即使输出 PCK 和可执行文件也会报 no solution file was found。启用插件的 headless 导出在退出时报 _EDITOR_GET，已改用 Xvfb。发布程序 stdout 有缓冲，输入前等待首帧 JSON。不要用固定等待或绕过 NP 发布包的移除机制。单物件的像素边界不证明复杂地图遮挡、可见 ID 或 G4/G5。
- 本轮测试模拟一次未保存的投影更新，标记 8 由夹具设置。Godot Headless 对照仍依赖引擎。不要把它们当作领域回滚、独立核心或战团验收证据。Ivan 只读工具只能在本次隔离命名空间内使用。不要在正式工程中启用无认证服务器。
- 事务夹具的哈希仅覆盖 `wall-17` 和整数三维位置，journal 仅为验证状态机而设，undo 依赖 journal 的 before 位置。它证明约定的边界和不变量，不实现正式地图存储、持久 journal、Godot adapter、`.sco` 导入导出或战团验收。`transaction.sh` 使用 pinned SDK 和 Bubblewrap，不要把缓存证据目录当成正式工程输入。
- 用户指定改用本机 Steam Warband / WSE2 + Wine 验收：允许使用只读 Steam 安装目录、`/opt/deepin-wine11-stable/bin/wine` 等本机 Wine 和隔离 Xvfb；所有 Wine prefix、日志与截图写入专用缓存 `~/.cache/godotmbtoolset/spike-451`，运行时只开放回环地址，不修改 Steam 安装目录和正式 MOD，不带入凭据或私有数据，仍禁止 `gh`、提交与推送。

## 本会话阶段记录

- 已完成事务状态机实现、隔离实跑、可重放检查、篡改反例、成组视觉证据、遮挡像素校验和文档证据更新。工作区仍未暂存、提交或推送，未运行 `gh`，未写入 Issues，未修改正式 MOD。
- 本阶段的视觉夹具仍是 disposable Godot geometry。中心射线和单像素样本能证明本夹具的遮挡契约，但不能替代 Warband `.sco`、Native、WSE2、Windows 或真人 Battle 验收。
- 本会话重放 `python3 -B tools/compatibility/visual_evidence.py /home/chjlxxc/.cache/godotmbtoolset/spike-451/visual.IIr8OlpY/evidence` 通过，结果仍为 revision 7、三帧和固定 PNG 哈希。
- 本会话运行了全部兼容性 Bash 脚本的 `bash -n`、兼容性 Python 文件的 `py_compile`、聚焦 Ruff、Node `--check` 和 `git diff --check`，均通过。Python 编译缓存被 `.gitignore` 忽略，工作区没有新增受跟踪影响的改动。
- 本会话只读清点显示 `wine`、`wine64`、`wsl.exe`、`powershell.exe`、`pwsh` 均不存在，没有发现 Windows 镜像、`Warband.exe`、WSE2 DLL 或运行中的 QEMU/Wine 进程。一次 `virsh` 管理器查询未及时返回，已中断，未启动或修改任何虚拟机。G4/G5 仍然 NOT VERIFIED。
- 本会话再次执行 `virsh list --all`，确认当前没有定义的虚拟机，且没有发现相关进程。没有启动、关机或修改任何虚拟机，也没有修改正式 MOD。

## Windows 验收接续

- 阶段一已读完本文件和第 4 节列出的关键文件。按原首条命令检查工作区和视觉证据。当前分支为 `chore/compatibility-spike-baseline`，HEAD 为 `85cde76`，暂存区为空。原始三张 PNG 回放通过，revision 7 和各帧 SHA-256 与 `docs/evidence/grouped-visual-evidence.json` 一致。保留原有改动，未重跑三组恢复、五组导出或 NP 直连对比。

## Wine 阶段 A/B 与启动初查

- 已按首条指令核实工作区和 Wine 11.0。Steam 安装有原版客户端和 WSE2 客户端、专服，根目录没有原版专服或 Native.txt。只使用 Native 模块的 WSE2 专服不能代表原版引擎。
- 初查用过未启用 Bubblewrap 的 Wine 和 Xvfb，无法保证这些启动只读或仅回环，不能用于验收。后续只接受全隔离的结果。隔离 Native 客户端退出码为 0，日志为空，原因未明。早前 WSE2 专服缺少 -r，native-dedicated-probe2/rgl_log.txt 末行为 Initializing lua...，没有 Battle 证据。
- 将 Xvfb、Wine、采集放在同一个 Bubblewrap 命名空间。用独立启动脚本和配置文件，禁用外网，只读挂载按需选择的资源，运行时数据留在专用缓存。清单关联进程、日志、端口、截图与场景哈希。未修改、提交或推送任何正式 MOD 源文件。

## Wine 验收阶段接续

- 本会话恢复时项目根目录缺少 `HANDOFF.md`，已从 T3 checkpoint `refs/t3/orchestration-v2/checkpoints/N2NjNjgzMzY4NWMyM2EwOTA1NjRlMjk4NGNjNDBhYjk/ordinal/1` 恢复并在此文件追加本阶段记录。
- 当前阶段目标是用只读 Steam 安装目录、隔离 Wine prefix、隔离 Xvfb 和 loopback-only 网络，实际启动原版 Native 与 WSE2 客户端及 WSE2 专服，记录加载、Battle、场景、进程、端口和截图证据。
- 本阶段执行顺序是先校验运行时和现有脚本，再让证据 manifest 覆盖启动配置、进程存活、日志关键词、场景哈希、端口和窗口截图，最后重放正例与篡改负例。
- 当前已知风险是原版客户端不一定支持命令行直接进入 Battle，WSE2 专服不代表原版引擎，Wine 日志可能为空。任何缺少游戏内事实的结果都标为 NOT VERIFIED，不把进程退出或非空截图当作 Battle 通过。

## Wine 阶段 B 进展（本会话）

- 本会话在分支 `feat/wine-acceptance-evidence`（基于 `origin/main`，HEAD `d1cfc7d`）上继续 Wine 验收。未运行 `gh`，未提交、未推送，未修改 Steam 安装目录或正式 MOD。专用缓存证据目录全部位于 `/home/chjlxxc/.cache/godotmbtoolset/spike-451`。
- `tools/compatibility/wine_acceptance.sh` 已支持四个 profile：`native`、`wse2`、`dedicated`、`dedicated_x64`；默认参数提示仍写 native/wse2/dedicated，待补 dedicated_x64 提示。脚本用 `bwrap --unshare-all` 隔离 Xvfb/Wine，只读挂载 Steam 安装目录，`/work` 与 `/home/test` 绑定到每次独立临时目录，`--bind` 把 `rgl_log.txt` 和 `Logs/` 重定向到运行目录；专服使用安装目录 `server_config.ini` 的私有副本，仅把 `bLoopbackServer`、`sServerAddress`、`iServerPort`、`sLogPath` 改为回环/运行目录，并把 `tools/compatibility/warband_battle.txt` 复制为 `Native.txt`。超时从 125 秒提高到 180 秒。
- `tools/compatibility/wine_acceptance.py` 已扩展：支持 `dedicated_x64` profile，记录可执行文件与场景 SHA-256、Wine 版本、接口、进程列表、窗口标题、UDP 7240 监听、证据文件哈希，并输出 `G1_scene_snapshot` 至 `G5_native_or_wse2_battle` 五道门的 VERIFIED/NOT VERIFIED 与 observations（process/window/map_lines/battle_lines/spawn_lines/server_lines）。`verify` 校验运行目录内 `work/server.ini` 等文件一致性。`tools/compatibility/warband_battle.txt` 是专服战斗启动指令（`set_game_type battle`、`set_map multi_scene_1`、双方各 16 机器人、端口 7240、`start`）。
- 实跑结果（均隔离、只回环，进程与窗口被观测到，但全部停在 `Initializing lua...` 附近，未出现 `Starting map` / Battle / 出生日志，UDP 7240 未绑定）：
  - `native`：`wine-native.x2pliImb`，engine 95 行，窗口 1024x746，G1 VERIFIED，G2-G5 NOT VERIFIED。
  - `wse2`：`wine-wse2.RuyPBFCc`，engine 401 行，完成 Native 资源加载并打印 `Loading time: 11658`，窗口 1024x746，G1 VERIFIED，G2-G5 NOT VERIFIED。
  - `dedicated`：`wine-dedicated.SXfUcf9E`（换用完整 `server_config.ini` 后）与更早的 `wine-dedicated.B3KJ6F9x`，engine 309 行，停在 `Initializing lua...`，无窗口、无 7240 监听，G1 VERIFIED，G2-G5 NOT VERIFIED。
  - `dedicated_x64`：`wine-dedicated_x64.X3yN5G9E`，engine 约 310 行，停在 `Initializing lua...`，无 7240 监听，G1 VERIFIED，G2-G5 NOT VERIFIED。该次运行在触发 429 前已写完 manifest，无残留 Wine/Xvfb 进程。
- 参考：Steam 安装目录 `Logs/` 下历史 rgl 日志显示 WSE2 客户端曾正常进入 `Starting game...` 乃至 `Starting map multi_the_hall in mode multiplayer_duel`，说明 Wine 下专服路径可能需额外等待、图形/网络初始化或不同启动参数；原版客户端目前只到资源加载完成。WSE2 专服不能代表原版引擎，G4/G5 仍为 NOT VERIFIED。
- 后续已按用户要求提交：分支 `feat/wine-acceptance-evidence` 提交 `44bd4ca`，包含 `todo.md`、`tools/compatibility/wine_acceptance.py`、`tools/compatibility/wine_acceptance.sh`、`tools/compatibility/warband_battle.txt`。尚未推送或创建 PR；`HANDOFF.md` 随后按用户要求单独提交以防进度丢失。
- 校验：`bash -n tools/compatibility/wine_acceptance.sh` 与 `python3 -m py_compile tools/compatibility/wine_acceptance.py` 通过。`todo.md` 的 Phase A/B 勾选等改动已包含在该提交中；工作区已无未跟踪改动。未推送、未创建 PR。

## 4. 未完成事项与下一步第一条指令（更新）

1. 恢复工作区和 Wine 版本，并检查是否有残留 Wine/Xvfb 进程：

   ```bash
   git status --short --untracked-files=all && /opt/deepin-wine11-stable/bin/wine --version && ps aux | grep -Ei 'wine|mb_warband|Xvfb' | grep -v grep
   ```

2. 继续排查专服停在 `Initializing lua...`：对比 Steam 安装目录 `Logs/` 历史成功日志，尝试 WSE2 客户端 `--module Native` 直接进入多人/或使用 WSE2 专服更长等待与 WINEDEBUG 日志，确认是否能写出 `Starting map`、绑定 UDP 7240；注意不要把进程存活或非空截图当作 G2-G5 通过。
3. 若实现可用的 Battle 启动路径，补充 `wine_acceptance.py` 的正例/篡改负例重放校验，再更新 `todo.md` 的 Phase B 清单。
4. 按任务要求，可在 `feat/wine-acceptance-evidence` 分支提交并推送、通过 HTTPS API（严禁 `gh`）向 `main` 发起 PR；提交前确认无凭据/私有数据混入。

## 5. 关键约束与已排雷结论（补充）

- 本会话任务明确允许自行规划提交/推送，且 `main` 有分支保护，应另起分支（当前 `feat/wine-acceptance-evidence`）发起 PR 合并；仍严禁运行 `gh`（含间接调用），不得带入凭据、私有数据或修改 Steam 安装目录与正式 MOD。
- 此前记录中“禁止提交与推送”是更早会话阶段约束；本会话以当前任务指令为准，且截至交接仍未执行任何提交或推送。

## READY_FOR_HANDOFF
