---
name: skill-issue-triage-p9
description: "只分析 P9000AG7/P9500AG7 工单、日志或现场异常，交付分层结论、根因证据与待核缺口。"
argument-hint: "例如：定位 Track 60980073 的根因；分析一键日志中的传感器异常"
disable-model-invocation: true
---

# P9 工单定位与证据交接

## 0. 子技能名称与调用入口

下表的技能名与各技能 frontmatter 的 `name` 一致；链接或路径用于读取 `SKILL.md` 全文，不是调用名。需要显式调用（例如 Level 2）时，通过宿主的技能入口传入完整技能名，不依赖自动发现。只读参考不算调用，也不能代替阶段授权。

若技能设置 `disable-model-invocation: true`，或宿主只允许用户触发，提示用户运行 `/<技能名>`，例如 `/onekey-log-analysis` 或 `/bmc-runtime-triage`，等技能实际加载后再继续。准确名称未注册或依赖无法调用时，列出技能名、卡住的阶段和需要补的入口；不猜目录别名、不跳过必需步骤。

| 用途 | 技能名 (`name`) |
|---|---|
| 读取 Track 工单或下载附件（只读） | [skill-track-fetch](../skill-track-fetch/SKILL.md) |
| 离线分析一键日志包 | onekey-log-analysis（先安装 BMC 市场依赖，按技能名称定位） |
| 登录实体 BMC 在线取证（SSH/Redfish/IPMI/串口） | bmc-runtime-triage（先安装 BMC 市场依赖，按技能名称定位） |
| 查单点案例和机台信息（只读参考） | [skill-debug-p9000ag7](../skill-debug-p9000ag7/SKILL.md) |
| 查已登记通用问题（只读参考） | [common-issue](../common-issue/SKILL.md) |

> **方法论来源**：远端 `IEC/copilot/ipt-bmc-marketplace` 仓库 `plugins/ipt-bmc/skills/bmc-issue-triage/SKILL.md`（master，2026-11-30 对照）。Phase 0-5 是本地路由和方法论映射，远端更新时对照 §2。

本技能只分析和交付证据，到 Phase 5 收口。复现如果需要改码、编译、更新设备或改变运行态，只交付实验建议与缺口。工单总调度用 [skill-issue-handler-p9](../skill-issue-handler-p9/SKILL.md)，本技能不自动调用。纯 CI/Jenkins 构建失败不归本流程。

## 1. Phase 0 接单与归类

1. **读工单**：track 单 → 调用 `skill-track-fetch` 产出结构化上下文（`context.md`，含「已确立的事实」「缺口清单」）；口述/散装日志包 → 跳过取单，直接从用户输入提取同样两节。已确立的事实不重问。
2. **四路归类，各落一句理由**：
   - 故障单 → 本流程继续
   - 明确需求单 → 输出需求与依据，交由请求方安排后续，不进故障回路
   - 模糊需求单 → 先 needs-info 澄清期望行为，成型后转出
   - 咨询单 → 按知识库与源码检索出结论后闭环（「设计如此」须 provenance 支撑，见 Phase 3 门禁）
3. **已知问题核对**：先查本项目既有结论——`skill-debug-p9000ag7` 的案例/定论节、`common-issue` 登记表、Downloads/track-* 历史上下文。命中且适用范围（机型/版本/症状/管理域）一致 → 「记载如此，待核对目标固件 provenance」；设计如此 → wontfix 走向（须 provenance）；已跟踪 → dup 指向原案。
4. **验证报告者说法**：现象是否成立（有无实测证据）、期望值出处、复现步骤是否完整。能证伪的直接出结论；缺料先澄清再进回路。

完成判据：归类 + 理由落定（needs-triage = 进行中；出口标注角色）。

## 2. 深井路由表（本地映射，唯一允许变动度最高的节）

| 远端引用（不是本地调用名） | 本地技能名或降级路径 |
|---|---|
| `data/skills/onekey-log-analysis`（离线日志包取证） | `onekey-log-analysis`（machine=g225b6 / 代码线=ami-spx profile 已在 references） |
| `data/skills/bmc-runtime-triage`（在线只读取证，含六道安全门） | `bmc-runtime-triage` |
| `data/skills/qemu-openbmc-verify` | **本地未建**：降级为「建议用户手动补做 QEMU 验证」或申请实体窗口，不无证执行 |
| `data/skills/knowledge-lookup` / `knowledge-build` | 本地知识库未建：按 §1 第 3 步只读核对既有结论 |
| 工单证据 | IPT Track：`skill-track-fetch`；其他工单使用请求方提供的只读材料 |
| `GLOSSARY.md` / `docs/agents/*` / 台账 | 机台访问信息 → 群台台账（RR12/RR13 见 `skill-debug-p9000ag7` 在线节与 machines/g225b6.md 在线映射节）；术语以本文件 Phase 2/3 与远端原文为准 |

## 3. Phase 1 反馈回路（方法论 anchor，远端原文口径）

红线：**没有可判红的回路，不准建理论**——读代码建理论之前，先让症状可观测。

- **观测型**（日志包回放、只读采集）：能确证症状、排除假设，**不能转绿**；静态文本禁止当因果证据
- **驱动型**（QEMU 复现、带外断言脚本、获准实机窗口）：可红可绿，是转绿验证的唯一合法载体

形态按代价升序：① 日志包回放（`onekey-log-analysis`）→ ② 带外 Redfish/IPMI 断言（触实机先过 `bmc-runtime-triage` 六道门）→ ③ QEMU（本地未建，见路由表降级）→ ④ 只读上机窗口（`bmc-runtime-triage` 全门）→ ⑤ 报告者复现 HITL（给可复制脚本采集）。

完成判据：驱动型 = 一条实跑过、观察过红、写得出绿条件的命令/脚本 + 原始脱敏输出；观测型 = 症状被实测确证。两者都构不成 → needs-info（向报告者要：可复现环境 / 现场采集物 / 复现窗口授权）。

## 4. Phase 2 判层（方法论 anchor）

[按需加载] 本地判层判据：症状显现面五层，一层一证据路径——

| 层 | 面 | 本项目证据路径 |
|---|---|---|
| 1 BMC 软件 | 软件/配置面 | 一键日志包 + 源码对照（g225b6.md §2 热点表 → packages/iecpack、libipmimsghndlr 等）|
| 2 BMC 硬件/BMC 域部件 | BMC 侧可观测 | `bmc-runtime-triage` 上机只读 + SEL/SDR/audit；物理量测交办现场 |
| 3 host 侧 | host 侧证据 | BMC 出接口证据后交办 host/BIOS |
| 4 测试方法或环境 | 报告侧 | 复现报告者步骤、对照 spec/需求 |
| 5 证据不足 | — | needs-info 出口 |

双面部件按面归层；两面同症两线并行。**本项目特化判层提示**（源自 `skill-track-handler` 案例积累）：审计日志条目还要过「日志归类 ≠ 根因」四层——触发根因 / 实际动作 / 日志表现（KCS/系统通道归类只是表现）/ 测试结论（g225b6.md §3）。

完成判据：命中层 + 判据 + 各备选怀疑层的证据路径写明。

## 5. Phase 3 取证

按判层和 §0 的规则调用对应技能：

- 层 1 → `onekey-log-analysis`（logs 目录见 ami-spx.md §1；源码热点 g225b6.md §2）
- 层 2 → `bmc-runtime-triage`（门 1-6 权威）+ SEL/SDR/audit 固定
- 层 3 → BMC 侧补 SEL/host 状态后出交办清单
- 层 4 → 复现报告者步骤、对照 spec
- 层 5 → needs-info

**冲突裁决**：现场实测（core、运行时快照）＞ 精确 provenance 对齐的源码 ＞ 未对齐源码与记载。**「设计如此」门禁**：须可复核构建 provenance（镜像↔CI↔各仓 revision 对齐）；ami-spx 线版本对齐未建立（ami-spx.md §3），当前全线禁「设计如此」终态。症状-根因至少两个独立方向印证；单一证据只列怀疑方向。

## 6. Phase 4 假设循环（驱动型专用）

前提：具备驱动回路。纯离线/只读单可以用 Phase 3 证据收口，但不能把静态链当因果实证。列出并排序 3-5 个可证伪假设，明确每个假设的最小对照、预期观测及反证；用已有或获准的只读对照排除替代解释。没有可信对照时明确标「根因未验证」，交付限制、替代证据和可执行的补验计划。需要改动系统的实验不在本技能执行。

## 7. Phase 5 出口

- **根因结论**（证据足）：四态判定（设计如此/疑似缺陷/证据不足/设计不满足需求）+ 分层结论 + 实测证据（透传草案/定稿等级）+ 未知/待核 + 无关噪音 + 交办清单（写系统应做什么与验收判据，不写文件路径行号）
- **状态建议**（不修改工单）：交办现场/host → ready-for-human；继续深挖 → ready-for-agent；设计如此 → wontfix；dup → 指向原案；证据不足 → needs-info 或 ready-for-human；设计不满足需求 → 建议进入需求流程
- **定位笔记**（needs-info 或跨会话长单）：**有工单号** → `Downloads/track-<ID>/triage-notes.md`（与 `skill-track-fetch` 的 `context.md` 同目录，append-only，每次 `## Round N (日期时间)` 头 + Supersede 字段；被推翻条目标 superseded 不删）。**无工单号** → `tmp/<task>-<YYYYMMDD>/`（严禁在 Downloads 伪造 track 目录）。写入前脱敏，凭据不落盘
- **交接证据**：仅返回交接材料：工单标识、目标机型、固件与源码对应关系、根因假设与替代解释、脱敏证据、复现命令和红绿判据、证据缺口。注明是否已证实属于目标固件的 BMC 代码；后续决策由请求方负责。

## 输出格式

结论 → 实测证据 → 症状/根因关系 → 未知/待核 → 无关噪音 → 交接证据 → 路径与抽样声明（直接访问 / SOCKS / 带外 / 离线；多机写明抽样）。
