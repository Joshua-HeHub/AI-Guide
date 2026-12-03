---
name: skill-sync-guide
description: '同步 AI 工作环境或排查市场技能入口时使用。统一维护 Joshua 定制、IASI/BMC 市场的操作、避坑和验收；默认仅报告，更新失败继续使用上一版市场，不恢复退役自建技能。'
argument-hint: 'report 只读报告；check 离线验证；install 安装；update 更新市场'
user-invocable: true
---

# AI 工作环境指南同步

## 三个来源

| 来源 | 职责 | 入口 |
|------|------|------|
| Joshua 定制 | 自建技能、执行纪律、本地适配 | `~/VSC_guide/common/`；独立指南仓库地址确认后再接入同步 |
| GitHub IASI | 通用工程技能 | `iasiv5/m`，`iasi@iasiv5-marketplace` |
| GitLab BMC | BMC 领域技能 | `IEC/copilot/ipt-bmc-marketplace`，`ipt-bmc@ipt-bmc-marketplace` |

旧 Gerrit `RR12_1_07` 源已停用，原副本和 step1/step2 脚本仅作归档。指南与固件项目解耦，不擅自创建远端、提交或推送。指南修改保存到 `common/`，工作区 `.github` 只是软链接。

## 操作入口

```bash
# 默认只报告市场重复，不联网、不删除
bash ~/VSC_guide/common/skills/skill-sync-guide/scripts/sync_all.sh

# 统一离线检查：行为测试和脚本语法
bash ~/VSC_guide/common/skills/skill-sync-guide/scripts/sync_all.sh check

# 明确授权后才安装或更新
bash ~/VSC_guide/common/skills/skill-sync-guide/scripts/sync_all.sh install
bash ~/VSC_guide/common/skills/skill-sync-guide/scripts/sync_all.sh update
```

单项报告、去重或入口修复不扩大为联网更新。市场重复按 IASI 优先，仅处理本地副本，不改上游。额外去重用 `marketplace_dedup.py`：默认仅市场，`--scope all` 才检查工作区，无 `--apply` 只预览。

## 更新失败策略

配套宏为 `~/VSC_guide/scripts/copilot-marketplace-sync.sh`：

1. BMC 新版本下载到候选目录，在那里去重、应用本地兼容补丁并检查插件结构；不先修改当前 BMC 目录。
2. IASI 使用 CLI 的原路径升级，升级前保存上一版市场文件。BMC 候选通过检查后才切换，最后维护标准技能入口链接。
3. 下载、升级、兼容检查或启用失败时退出非零，继续使用更新前的市场内容。**不恢复、不重新启用任何已退役的自建技能。**初装没有旧版时失败即停止。
4. 成功后上一版市场文件保留在 `~/.local/share/copilot-market-versions/`，临时候选和认证脚本清理。当前版本以插件 manifest 为准，不在记忆里抄版本号。

兼容补丁 `~/VSC_guide/scripts/marketplace-local.patch` 只改本地 BMC 对重复技能的路径引用；新版不匹配则不切换。不得用整仓库强制重置、清理或覆盖用户定制来完成同步。

## 已批准的内容归属

`grilling`、`grill-with-docs`、`domain-modeling`、`writing-for-agents` 已获用户批准仅保留 IASI 内容；旧自建副本及对应 npx 安装记录已退役，不因更新失败而恢复，也不重新复制同名本地包装。

其他自建副本仅在授权且整个目录一致时自动隔离；有差异、未知软链接或无法确认的副本保留。用户逐项批准的退役只按准确清单执行。隔离备份在 `~/.local/share/copilot-skill-quarantine/`，来源、摘要和批次从 manifest 读取。

## 市场技能定位

先按技能名读取已安装市场的 `SKILL.md`，再依请求决定参考还是调用。本轮已给出的路径直接复用，不为定位技能触发联网更新。常规安装目录为 `~/.copilot/installed-plugins/<market>/<plugin>/skills/`，BMC Live 目录为 `~/VSC_guide/marketplace/ipt-bmc-marketplace-live/plugins/ipt-bmc/skills/`。

VS Code 从标准 `.github/skills/` 发现技能；其实际 `common/skills/` 目录可以链接到市场原文。链接是入口，不是独立内容副本。宏末尾调用 `--link-marketplaces --apply` 保持链接，拒绝覆盖本地内容；去重跳过实际目标就是市场原文的链接。

## 避坑与验收

| 坑点 | 规则 |
|------|------|
| CLI 已安装，但 VS Code 没有斜杠 | 分开验收 CLI、标准入口和客户端菜单；文件检查通过不等于界面通过 |
| 去重删掉唯一入口 | 先确保宿主能使用市场版，再移除旧内容；保留指向市场原文的标准链接 |
| 更新失败带回旧自建技能 | 继续用上一版市场，不从隔离区恢复退役技能 |
| 入口链接被当作重复副本 | 比较实际目标，市场原文链接不重复隔离、不再复制 |
| 同名路径或调用限制 | 不猜宿主选择顺序；`disable-model-invocation: true` 仍允许手动斜杠，调用遵守宿主权限 |
| 本地克隆或缓存过期 | 查看实际 manifest 和提交；旧 README 不能代表线上版本 |
| 凭据在命令或日志中泄漏 | 按执行纪律保密；脚本静默读取已有访问台账，不输出账密，不要求用户发到聊天 |
| 把某次失败推测写成平台事实 | 设置存在不等于已生效；此前自定义搜索路径未恢复斜杠，不能称为已验证方案 |

标准链接只桥接 skills，不保证插件的 commands、hooks 已在 VS Code 启用。更新命令存在也不能证明所有宿主没有后台更新；其他客户端路径需另行核对。

验收分三层：`check` 证明离线行为与语法；只读扫描和 `readlink` 证明文件与来源；实际斜杠菜单和小任务验证证明宿主可用。未完成的层级明确标注，不把“标准入口可读”写成“菜单已恢复”。

## 知识归属

本技能是同步操作和避坑的唯一说明。通用敏感信息保护、授权和证据标准留在现有执行纪律，不另抄一套。

目录一致性、链接目标、幂等和失败使用旧版由现有脚本及测试约束。版本、备份批次、退出码留在 manifest 和 `/tmp/AI_terminal/` 日志；临时验收状态留在当前任务记录。Agent 记忆只保留指向本技能的一条导航，不再记录重复 SOP 或不断追加过程状态。
