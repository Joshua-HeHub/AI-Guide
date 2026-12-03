---
name: common-issue
description: "用于登记和维护 BMC 通用问题：源码跨项目核查、Jiguang master 对照、共享问题列表登记、问题关键字超链接、关联排查 sheet、项目排查状态和周会日期。用户提到通用问题、common issue、问题列表、排查记录表、Jiguang 是否也有、创建问题 sheet 时使用。"
---

# Common Issue

把一个 BMC 共性问题从源码证据推进到共享问题表。源码结论、表格记录和项目完成状态必须一致；不能因为一个项目已修复就把跨项目问题写成完成。

## 总原则

1. **脚本优先**：源码比较优先使用 `git show`、`git grep`、`rg` 和小脚本；表格字段、日期、sheet 名和范围优先使用 `scripts/common_issue_ops.cjs` 生成或校验。浏览器只负责 Excel Online 的登录、选区、复制 sheet、粘贴和保存。
2. **先证据后登记**：先固定仓库、分支、commit 和目标文件，再写表格。目录名不是项目证据；`kk` 等无 Git 元数据的目录不能当作 Jiguang master。
3. **分项目判断**：至少核查 P9500AG7/P9000AG7 当前目标和 Jiguang `origin/master`；需要时再查 P5000、DPU 或其他明确项目。源码相同只能说明源码风险相同，不能说明镜像或实机已复现。
4. **状态保守**：只有所有受影响项目都完成排查、结论和必要验证后，J 列才写 `已完成`；只完成一个项目或发现其他项目同样受影响时写 `排查中`。
5. **遇到冲突先弹框**：目标行已有内容、sheet 已存在、当前用户正在编辑、剪贴板不可用、无法确认项目归属或状态含义时，停止写入并使用 `vscode_askQuestions`。不要覆盖记录，不要盲目重试。

## 源码核查

### 固定基线

脚本化执行以下只读检查，输出保存到当日 `/tmp/AI_terminal/YYYYMMDD.log`：

```bash
rtk proxy git -C <repo> status --short --branch
rtk proxy git -C <repo> rev-parse --show-toplevel
rtk proxy git -C <repo> ls-remote <remote> refs/heads/master refs/heads/P9500AG7
rtk proxy git -C <repo> show <commit>:<path>
```

Jiguang 优先使用共享仓库的 `origin/master` 对象：

```bash
rtk proxy git -C /bmc/joshua/P9000AG7 show origin/master:<path>
```

用脚本或 `rg` 比较实际控制路径，不只搜索文件名：

```bash
rtk proxy git -C /bmc/joshua/P9000AG7 show origin/master:<path> |
  rtk proxy rg -n -C 4 '<condition>|<failure message>|<resource call>'
```

每个项目记录：仓库、分支或 ref、commit、目标函数、是否存在问题、证据层级。没有证据的项目写“待核查”，不写“无影响”。

### 影响项目与状态

- 目标项目有问题：加入 C 列“受影响项目”，例如 `P9500AG7、Jiguang系列`。
- 只看到一项目有问题：其他项目仍未检查时，J 列写 `排查中`。
- Jiguang `origin/master` 等其他 codebase 存在同一控制路径时，C 列必须包含 `Jiguang系列`，并在 K/L 或 I 列说明“Jiguang系列 codebase 需要排查”。
- 所有 C 列项目均完成排查并有结论后，才可把 J 列改为 `已完成`。

## 共享表登记

目标工作簿是 BMC 通用问题修复排查记录表，默认页签为 `问题列表`。先读取表头、上一行、目标行和实际页签。不要依赖固定行号。

### 行字段规则

当前表格常见列：

- A：编号，通常是公式。**sheet 名和超链接使用 A 列计算出的实际编号，不使用行号**。
- B：关键字，必须是指向关联 sheet 的内部超链接，显示文字尽量只写关键词，例如 `fclose`。
- C：受影响项目。
- D：报告人。
- E：开始排查日期，使用下一个未来周五，不使用已经过去的周五。用脚本 `nextFriday()` 计算。
- F：文档链接，必须是可点击的 Redmine/Gerrit/正式文档链接；不要只写裸编号。
- G：截止日期公式，沿用上一行公式格式。
- H：影响范围。
- I：问题描述。
- J：排查状态，所有受影响项目完成前写 `排查中`。
- K/L 及 M 之后：按上一行模板填写；创建新 sheet 时保留表头。

### 新关联 sheet

1. 从上一行关键字的实际内部链接读取模板 sheet，例如 B104 可能指向 `99-DHCP!A1`；不要按“上一行号”猜模板。
2. 复制该模板 sheet，不要新建空白 sheet。
3. 计算 `sheetName = <A列实际编号>-<关键字>`，例如 A105 显示 104、关键字为 `fclose` 时，sheet 名是 `104-fclose`。
4. 复制完成后清空模板使用范围中 M 列及右侧的**数据内容**，但保留第 1 行表头。典型范围为 `M2:<lastUsedColumn><lastUsedRow>`；不要清空 M1:T1 等表头。
5. 关联 B 单元格使用：

```excel
=HYPERLINK("#'104-fclose'!A1","fclose")
```

6. 清空前后都回读关键范围；确认新 sheet 唯一、名称正确、M1:T1 表头保留、M2 及右侧使用范围为空。

### 脚本与 Excel 操作顺序

- 先运行 `scripts/common_issue_ops.cjs` 生成日期、sheet 名、内部链接和清空范围。
- 用 Excel Online 脚本能力做预检：找到唯一可见 Excel frame、确认目标页签、确认没有活动编辑、确认剪贴板写入可用。
- 一次粘贴一行或一个确定范围；粘贴后逐格通过公式栏回读。
- 等保存标记，再刷新或用 SharePoint 文件下载回读确认云端持久化。
- 脚本、剪贴板、保存或回读任一环节失败时停止，不用逐格盲写替代。
- 所有浏览器写入前后保留相邻记录未变化的证据。

## 弹框条件

遇到以下情况必须先问用户：

- A 列实际编号与预期 sheet 名不一致。
- 关键字已有链接但目标 sheet 不存在，或模板 sheet 不明确。
- 目标行不是空行，或已有记录与本次问题相似。
- Jiguang/P5000/DPU 等项目是否纳入排查范围不明确。
- 发现其他项目也有问题，是否扩大 C 列和后续排查范围需要决定。
- 剪贴板权限、保存状态或刷新回读失败。

问题表登记本身不替代 Track/Redmine；涉及外部系统写入时按对应 skill 先取得授权。

## 交付检查

结束前必须能回答：

- 源码检查了哪些项目、各自结论是什么？
- A 列实际编号是多少，B 列是否链接到正确 sheet？
- 新 sheet 是否从正确模板复制？表头是否保留？M 列后是否清空？
- E 列是否为未来周五？F 列是否可点击？
- C/J 是否准确反映全部项目排查状态？
- 表格是否保存并回读确认？

不要把“已登记”写成“问题已修复”，也不要把单一项目实测扩展为所有 codebase 通过。
