# 代码线 profile：ami-spx（AMI git-spx V9.3 + MDS V13.4，P9000AG7/P9500AG7 线）

> **本地项目**：`/bmc/joshua/P9000AG7/`（G225-B6 / G225-B6-2，AMD Turin，BMC AST2600，ARM 32-bit Buster）。
> **配置**：Base = `configs/Quartz.PRJ`；DPU/SmartNIC = `configs/QuartzDPU.PRJ`。
> **代码仓**：本地 git-spx 树（Mercurial 风格 `packages/<pack>/packages/...` 布局），远端 Gerrit refs/for 工作流。与 IEC openbmc/ByteDance 两线的 Yocto layer 结构**不同源**，插件拼装机制不适用本线。

## ⚠️ 本线与 dreport 包形态的差异（先读）

AMI MDS 框架产出的一键日志包外层目录是 **`OneKeyLog/`**，不是 obmcdump 平铺。SKILL.md §1 的"四种外层形态"表在本线**不适用**；判断 dreport 结构的两道门（找 `dreport.log`+`summary.log`）在本线应改为：

- 先找 `OneKeyLog/OneKeyLog.log` 与 `OneKeyLog/configuration/` 布局确认包合法性
- 无此结构 → 判"非 AMI MDS 一键日志包"，停下告知用户，不硬析

包内证据分层逻辑（evidence-methodology.md §2 两级事实源）不变：`runningdata/` 家族 ≈ 运行时层，配置/审计 ≈ 快照层，`log/extlog/audit.log` = 持久跨重启证据。

## 1. 包内证据分层（ami-spx 对应表）

| 层级 | ami-spx 输出 | 对应通用概念 |
|------|-------------|-------------|
| 审计/持久日志 | `log/extlog/audit.log` | persistent audit（跨重启） |
| 服务日志 | `log/log/notice.log`、`log/log/err.log`、`log/log/sel.log` | journal/SEL 家族 |
| 设备清单 | `configuration/mc_info`、`configuration/fwinfo/bmc_ver_current` | fru/版本家族（firmware 版本锚点= bmc_ver_current） |
| 运行时快照 | `runningdata/rundatainfo/ProcessStatus`、`IPMIMainps`、`sensor_list`、`sdr_elist` | IPMI 栈/进程/sensor 层 |

- **版本锚点**：以 `fwinfo/bmc_ver_current` 为准；对应 SKILL.md S4 版本对齐时，本地树镜像 = `workspace/Build/output/rom.ima`，Release 产物带版本目录。**版本串命中 ≠ 镜像构建时源码状态**（同 Yocto 线的 provenance 铁律）。
- **时效审计**：同样适用——先确认采集开始时间，采集前的日志不能归因当前复现步骤。

## 2. 代码取证路径（相对 `/bmc/joshua/P9000AG7/packages/`）

| 查什么 | 位置模式 |
|--------|---------|
| PDK/平台定制 IPMI | `iecpack/packages/pdk/**`（如 `libipmiiecpdk-src/data/`） |
| IPMI 消息处理 | `common/packages/libipmimsghndlr-src/data/MsgHndlr.c` |
| PDK 内部 API | `common/packages/libipmipdkapi-src/data/CoreAPI.c` |
| 审计/rsyslog | `iecpack/packages/common/packages/libipmiieccommon-src/data/iec_func_rsyslog.c`、`iec_thread_rsyslog.c` |
| iecpack 配置生成 | `iecpack/`（生成配置、iec 打包流程相关） |

- 首选热点符号速查见 [machines/g225b6.md](../machines/g225b6.md) §2（machine 特有，不在本线层重复）。
- **本地树纪律**：分析前用 `git status` 确认 checkout 干净或记录 dirty；源码结论须注明对齐的 branch/commit——本地树可能与现场固件版本不一致，未对齐时禁出"设计如此"（同 S7 门槛）。

## 3. 版本对齐（S4）——**未校准，骨架**

- Release 产物（`Release/`）带版本目录；固件版本串在 `bmc_ver_current`；构建 provenance 锚 = `workspace/Build/output/rom.ima` 对应的 git-spx build 记录。
- tag/版本派生规则**未核对**；镜像↔CI↔各仓 revision 对齐链未建立——**当前全线禁「设计如此」判定**，上限 = 疑似缺陷/证据不足（SKILL.md S7）。
- 校准前置：需一次正式版构建记录 + 对应包样本做首例校准并回写本节。

## 4. 日志归类陷阱（本线审计日志必读）

本线审计模块（`iec_func_rsyslog.c`/`iec_thread_rsyslog.c`）会把内部 PDK API 复用 `SYS_IFC_CHANNEL(0x0F)`/KCS 会话标识的情况**归类为 KCS 来源**。这是**日志表现**，不是触发根因——详见 [machines/g225b6.md](../machines/g225b6.md) §3 四层模型。同线案例：Track 60980073（432 条 Set Sensor Threshold 全 Normal，根因是阈值同步被触发而非 KCS 异常）。

## 5. 新增 machine/项目时怎么扩

对照 codebases/ots-onetree.md（参见已安装市场技能的 ots-onetree.md） §5 的结构：每个新 AMI 线项目建独立 `machines/<machine>.md`，登记配置 PRJ 文件、源码热点路径、案例先验；表头注明核对日期与校准样例来源。
