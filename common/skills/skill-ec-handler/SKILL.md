---
name: skill-ec-handler
description: "用于 Inventec TAO-PDM 的 EC/ECO/ECR 处理：按料号判断 Software Document 首建或进版，创建/Revise Software Document，填写 FW 属性，建立 Document 与 EC 关系，处理 OneDrive/SharePoint 链接、Check In、Submit 以及 Teamcenter 上传失败排查。用户提到 PDM、EC、ECO、ECR、Software Document、FW 上传、redline、进版、Check In、Submit 或需要按 Part Number 查文档时使用。"
---

# EC Handler

## 目标

完成 TAO-PDM 中 FW EC 的闭环：确认 EC 类型和目标料号，正确创建或进版 Software Document，建立 Document 与 EC 的关系，保存发布包位置，最后按用户确认执行 Check In 和 Submit。

## 执行顺序

### 1. 先锁定对象和范围

先从当前 Work List、ECO Task 或用户提供的表格确认：

- EC/ECO/ECR 编号、类型、Project、Task 备注。
- 目标 Host BMC / Switch BMC 范围。
- Firmware Part Number、上阶 Part Number、目标 FW 版本。
- 是否只处理某一个料号；不要因为发布包包含多个组件就扩大范围。

完成标准：能明确写出 `目标料号 + 上阶料号 + FW 版本 + 当前 EC 编号`。

### 2. 按目标料号搜索 Software Document

在 Advanced Search 中选择 `Software Document`，优先使用精确 `Part Number` 搜索；如果需要，再用 Document No、FW File Name、Document Name 或 Project 辅助搜索。

必须区分：

| 搜索结果 | 处理方式 |
|---|---|
| 目标料号没有 Software Document | 走首次创建路径，通常是 revision A 的新 Document |
| 目标料号已有当前 Software Document | 走 Revise 路径，创建新 revision |
| 只搜到相似名称但 Part Number 不同 | 不能当作目标文档，继续按料号确认 |

完成标准：保存搜索结果证据，明确是“首建”还是“进版”。

### 3. 判断 ECO、ECR 和 Redline 分流

不要仅因为是 FW 发布就自动创建 ECR。

- **首次上传新料号**：通常由已有 BOM Stage Change ECO 驱动，创建 Software Document，填写 `Related ECO Number`，建立 Document 与 ECO 关系。
- **已有 Software Document 的 FW 变更**：通常 Revise 旧 Document；如果流程要求软件变更说明，再使用 Software 类型 ECR，并创建 Document Redline / Part Redline。
- **BOM Stage Change ECO** 不一定允许 `Software Test to ECO` 关系；若权限返回 `21rltcom15`，不要重复重试或伪造关系，改查该 ECO 允许的关系（例如 `Is Referenced By` 或 `Affects Documents`）并以现有流程模板为准。
- ECO 不能直接通过 `Attach Relation` 关联 `ZIP File`；若报错包含 `ECO and ZIP File`、`Attach Relation`、`21rltcom15`，说明关联层级走错。ECO 应关联 Software Document，实际 ZIP 应进入 Software Document 的 `Files`，不要把 ZIP 当成 ECO 的直接关系对象。

完成标准：能解释为什么当前任务需要或不需要 ECR/Redline；没有证据时标注“待 EC Coordinator 确认”，不要自行创建额外 EC。

### 4. 创建或 Revise Software Document

#### 首次创建

路径通常为：`Create -> Inventec Items -> EDM Module -> Software Document`。

常用字段：

- `FW File Name`：文件主名，不带 `.zip`、`.ima` 或 `.hpm` 扩展名。
- `Algorithm`：按历史同类文档填写，例如 `Byte sum (x32)`。
- `Checksum`：确认 PDM 约定；P9500AG7 示例使用发布包内 `.ima` 的 SUM32，不是 `.hpm` 的 SUM32。
- `SW Ver/Date Code`：目标版本。
- `Related ECO Number`：当前 ECO 编号。
- `Project Name`：项目名。
- `Doc Type Display`：使用合法完整值，例如 `FBS-Firmware Binary & Specification`；缺少 `FBS-` 前缀会触发 `(iegnddoc01)`。
- `Stage`：按 EC 要求，通常为 `MP`。
- `Part`：目标料号、当前 Part Revision、Sequence。
- `Location/URL`：可先保存 SharePoint/OneDrive 发布包链接，作为文件位置记录；这不等于已上传实际附件。

#### 进版

先使用 PDM 的 `Revise`，保留历史 Document，不覆盖旧 revision。根据同类历史 ECO 填写 Problem/Solution、旧值和新值；若有 Part Redline，明确 numeric/alphabetic/unchanged 进版方式。

完成标准：重新打开 Document Properties，逐项回读 FW 名称、版本、Checksum、Related ECO、Part、Project、Stage、Doc Type 和 Location/URL。

### 5. 建立 Document 与 EC 的实际关系

仅填写 `Related ECO Number` 不足以证明关联完成。

在 Document 的 `Related Items` 中使用合法关系：

1. `Search and Add`。
2. 按 `ECO(ECO Number)` 或 `Document No` 搜索目标对象。
3. 选择关系类型。
4. 完成后展开关系并回读目标 EC 编号。

完成标准必须同时满足：

- Properties 中存在正确的 `Related ECO Number`；
- Related Items XML/页面中存在实际关系和目标 EC。

### 6. 处理发布包位置和实际附件

OneDrive/SharePoint 链接可以填入 `Location/URL`，但不能替代 PDM Vault 附件。

- `Check In`：将实际文件登记/上传到 PDM Vault。
- `Submit`：提交 Document 进入生命周期签核。
- 只有 URL 而没有 Files 附件时，不能说上传完成，也不要提前 Submit。

PDM Enterprise 旧版常依赖 `TcEntWebExt` / `DMDragNDropWebExt` / `DMUploadWebExt` 和 Windows Native App：

- Linux 远程浏览器可能无法弹出文件选择器或调用 Native App。
- SharePoint 下载成功不等于 PDM 上传成功。
- Batch Upload 需要账号有 Work/Vault Location/Staging Area；没有时会报 `No Work/Vault Location/Staging Areas found`。
- 0 字节附件记录只是占位，不是成功上传；测试产生的占位记录必须清理并回读 Files 为空。
- 不要手填文件大小、伪造上传状态或重复盲传。

实际上传成功的判据：Files 页面显示正确文件名、非零 Size、创建者和 Vault Location，并能重新打开/回读。

### 7. Check In 与 Submit 的门禁

默认顺序：

1. Document Properties 已回读。
2. Document 与 EC 实际关系已回读。
3. Files 中实际附件已回读。
4. 向用户报告当前状态和待签核内容。
5. 用户确认后执行 `Check In`（如仍需要）。
6. 用户再次确认或明确授权后执行 `Submit`。

用户只要求“先做第一步”时，只执行对应的属性/链接保存，不执行 Check In 或 Submit。

## P9000AG7 已验证参考

本次 Host MLB BMC 示例：

- ECO：`2026-ECO-051301,A,1`，类型 `IEC Change - BOM Stage Change`。
- 新料号：`1210B1227701,A01`，上阶：`1395A3757909`。
- 新建文档：`K-SD-1210B1227701-0-0,A,1`。
- FW：`Inventec_P9500AG7_BMC_1.09.00`，PDM Checksum：`ae5f268c`。
- Document 属性 `Related ECO Number=2026-ECO-051301`。
- Document 侧实际关系：`Is Referenced By -> 2026-ECO-051301,A,1`。
- 文档状态：`Working`；实际 ZIP 附件尚未因 Native App 限制上传。

历史对照：`K-SD-1210B1114201` / `K-SD-1230B0372201` 是旧料号的 1.06.03 文档，不能因为名称相似就对它们做本次 1.09 进版。

## 常见坑

- 把项目名变化误判为进版条件：真正决定首建/进版的是目标 Part Number 是否已有 Software Document。
- 只填 Related ECO Number 就宣布“已关联”：必须回读 Related Items 实际关系。
- 把 URL 当成附件：Location/URL 只是位置字段，Files 才是 PDM Vault 文件。
- 把 BOM Stage Change ECO 强行挂到 `Software Test to ECO`：先看访问规则，`21rltcom15` 表示关系不允许。
- 看到 `ECO and ZIP File` 的 `Attach Relation` 报错时，不要继续尝试 ECO 直接挂 ZIP；回到 Software Document 的 `Files` 执行实际文件上传。
- 用不完整的 Doc Type Display：`Firmware Binary & Specification` 可能报不存在，应从合法值选择 `FBS-Firmware Binary & Specification`。
- 误把 `.hpm` 的校验值填入 PDM：先验证历史同类文档，P9000AG7 示例使用 `.ima` SUM32。
- 自动化浏览器弹窗失败后反复重试：先判断是否缺 Teamcenter Web Extension/Native App；多次失败后切到 Windows 原生 PDM 浏览器或由用户上传。
- 看到 0 字节附件就认为完成：必须以非零大小和 Vault Location 回读为准。