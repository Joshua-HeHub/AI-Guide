---
name: skill-track-fetch
description: "只读拉取单张 IPT Track 工单的结构化上下文：读取 SIT 报告字段（Synopsis/Detail/Comments/Root Cause/Status/Owner）、校验并下载附件（一键日志包），落地到本地工作目录。适用于用户提到读取 track、拉取工单、获取 track 详情、下载工单附件、分析前先取单。批量统计请用 skill-track-report；回复写回请用 skill-track-handler。"
argument-hint: "例如：拉取 Track 60980073 的报告和附件"
disable-model-invocation: false
---

# Track Fetch Skill（单票只读拉取）

从 IPT Track 拉取**一张工单**的完整上下文，产出结构化工单上下文供下游消费（issue-triage / onekey-log-analysis / debug-p9000ag7）。全程只读：不改 Status/Owner/Comments/Root Cause，不提交任何表单。

## 职责边界

| 需求 | 用哪个 |
|---|---|
| 单票深度拉取（本 skill） | 读字段 + 下载附件 + 结构化输出 |
| 批量统计/图表 | [skill-track-report](../skill-track-report/SKILL.md)（`track_bulk_download.py` 增量同步） |
| 回复写回（Answer/Change、状态/Owner 变更） | [skill-track-handler](../skill-track-handler/SKILL.md)（弹框确认门禁；凭据规范以彼处「账号与安全」为单一事实源） |

## 账号与安全

完整继承 `skill-track-handler` 的「账号与安全」节：优先复用当前浏览器已登录会话；凭据只从 `/bmc/joshua/.config/track_handler/credentials`（600）读取且不回显；终端访问 `track.example.invalid` 超时不判定附件不存在，改走浏览器会话同源 `fetch(..., {credentials: "include"})`。

## 流程

1. **定位工单**：从用户输入或当前页面取 Defect ID；以 Defect ID 为主键建工作目录：
   ```text
   Downloads/track-<defect-id>/
   ```
2. **读取字段**：记录 Defect ID、Project、Priority、Status、Owner、Submitter、Synopsis、Detail Description、Comments/Answer、Root Cause、附件清单（文件名/大小/时间）。Detail 过长时用 Playwright 读 `textarea.value`，不依赖快照截断文本。字段对应关系见 skill-track-report「curl 通道固化结论」节的 ctl* 映射。
3. **下载附件**：
   - 链接形式：`AttachFilesEx%2F<defect-prefix>%2F<defect-id>%2F<filename>`，读 `<a>` href 后同源 fetch 下载
   - 落地 `Downloads/track-<id>/attachments/`，同名已存在时确认归属再决定复用或换目录
   - 校验：`rtk run 'gzip -t <archive> && tar -tzf <archive> | head -80'`；损坏或异常结构如实记录，不猜测内容
4. **一键日志包标记**：解压出 `OneKeyLog/` 结构时，在输出契约中标记 `onekey_bundle=是`，并注明下游可交 `onekey-log-analysis`（ ami-spx 线 profile）接手；只标记不代做分析。
5. **产出结构化上下文** 写入 `Downloads/track-<id>/context.md`，格式：

```markdown
# Track <ID> 上下文（拉取时间 YYYY-MM-DD HH:MM）
## 元数据
ID/Project/Priority/Status/Owner/Submitter/Synopsis
## 描述与历史
Detail 摘要、复现步骤、Expected/Actual、[Verification]、历史 Comments 要点（按时间序）
## 版本信息
固件版本、BIOS/OS、机台/配置（从 Detail 或附件提取；缺失则标注"单票未提供"）
## 附件
文件名 | 大小 | 类型 | onekey_bundle 是/否 | 本地路径 | 校验状态
## 已确立的事实
（仅逐字来自单票内容的客观事实；不含推断）
## 缺口清单
（下游可能需要而单票未含的：症状发生时刻、复现步骤完整性、日志包有无等）
```

「已确立的事实」与「缺口清单」是下游 issue-triage Phase 0 的直接输入；一句话症状若单票可见则列入事实，不可见则在缺口清单标注（onekey 门禁 1 需要用户补充）。

## 宽表监控模式（总表+简报，2026-11-30 定型）

> 斜杠命令入口：`/track-automate`（`~/.vscode-server/data/User/prompts/track-automate.prompt.md`，定时巡检用，内含同步命令、降级路径与解读纪律）。本节是命令背后引用的模式文档。

用户要求"每次触发先拉全量更新再过滤出与我相关的"时，用此模式——复用 skill-track-report 的 `track_bulk_download.py`，不重复造取数代码：

```bash
sk=/bmc/joshua/.github/skills/skill-track-report
python3 $sk/scripts/track_bulk_download.py --brief --person "Joshua He"
```

一次执行完成四件事：

1. **增量同步 P9500AG7 总表**：1 个列表请求对比 Last Change，只下载新增/变化条目到 `data/P9500AG7/details/`（本地总表常驻，随时间积累成全量）
2. **三条件过滤相关集**：Owner=本人 ∪ 回复作者含本人 ∪ 标题含 `host-bmc`（`--headline` 可改，逗号分隔多关键字，空串关闭）；与上一次过滤结果 diff 出 `NEW` 标记（新增相关 = 首次进入相关集）
3. **双格式简报**落地 `data/P9500AG7/`（更新式固定名，只维护一个文件，日期写正文）：
   - `P9500AG7 Host BMC track 状态.md`——AI 直接消化：每条含 Status/Priority/Owner/相关性/最新处理结果/标题，分「本人待处理」「已完结（Closed/Fixed/Verified）」「已回复（Answered）」「其他 Owner（非终态）」与「其他未完结/待分类」；Fixed 单标注等待 BMC X.XX 发版，Assign 给 SIT 的写明等待 xxx 做什么
   - `P9500AG7 Host BMC track 状态.html`——浏览查看（自包含样式，NEW 高亮）；生成后必须按下节发布到 Web 服务，交付固定 HTTP 链接。
4. **stdout 尾部 `BRIEF_JSON=` 概览**：total / need_action / new / brief / html / ids_action，供本 skill 解析后向用户播报（"需处理 N 条，其中新增 M 条，ID 列表…"）

变体：`--refresh` 全量重下（周期校准）；`--offline` 纯本地过滤（断网演示）；`--person` 换人只重过滤不重取数。在线同步失败时降级 `--offline` 并标注数据截止时间。

### HTML Web 交付（宽表模式必做）

在线同步或离线降级生成简报后，均执行：

1. 将本次 HTML 复制到 `/bmc/joshua/.answer-me-with-html/pages/p9500ag7-track.html`，每次覆盖此固定文件。
2. 检查 `http://127.0.0.1:8899/p9500ag7-track.html`：已有服务且目录匹配时复用；没有服务时，用支持跨回合存活的后台进程工具启动静态服务：
   ```bash
   python3 -m http.server 8899 --bind 127.0.0.1 --directory /bmc/joshua/.answer-me-with-html/pages
   ```
   Bash 工具使用 `mode="async", detach=true`；遵循运行时审批要求。仅服务预览目录，不暴露 Track 原始数据、凭据或 Cookie。端口被其他服务占用时，保留其进程，明确报告冲突。
3. GET 请求必须返回 HTTP 200，且响应正文与本次 HTML 一致，才算发布成功；仅端口监听或首页可达不足以完成验证。
4. 最终回复提供可点击的 [HTML 简报](http://127.0.0.1:8899/p9500ag7-track.html)，同时保留 Markdown 文件链接。服务无法启动或验证失败时，明确说明原因并提供本地文件作为降级交付，不宣称 Web 已可用。

## 单票模式与宽表模式的选择

| 用户说 | 模式 |
|---|---|
| "拉取 Track 60980073"、"读取这张单" | 本文上方单票流程 |
| "有哪些 track 要处理"、"track 简报"、"拉一下 track 更新" | 宽表监控模式（本节） |
| "统计/图表/全部 bug 报表" | 转介 [skill-track-report](../skill-track-report/SKILL.md) |

## 完成标准

- 全部字段读齐或在 context.md 标注缺失原因
- 附件下载并校验完成，或记录浏览器会话受阻原因
- context.md 已生成可直接粘贴给下游 skill
- 未发生任何写回操作；不重复下载已校验附件
- 宽表模式：BRIEF_JSON 已解析并向用户播报简报结论，md+html 均落地；按「HTML Web 交付」验证并提供固定 HTTP 链接，或明确标注 Web 交付受阻及本地降级路径
