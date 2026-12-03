---
name: skill-debug-p9000ag7
description: "用于 P9000AG7 单点调试、代码/配置背景分析和在线实机排查（合并自 common skill-debug-issue）。适用于：eth0 No Reading、OCP/CPLD 已知问题、lancfg2、PrimaryRMCPPort、RMCP 623、runtime=0、lan-over-USB、usb0、channel 7、Ethindex 2、InbUpdate、带内升级失败、Incorrect username or password、首次带内 IPMI 命令报错、KCS 收包、unexpected ID、保留配置、恢复出厂后可用、Graphify、graph.json、docs/graphify-analysis、sensor、iecpack、生成配置、代码关系分析；以及：在线排查、在线实测、RR13、RR12、访问台账、pass.md、机台信息、machine info、一键日志、onekey log、CollectAllLog、串口、minicom、ttyUSB、Redfish session、FwInfo、Flash 2、切换 Flash、双镜像、active image、正式版测试版、core dump、在线采集。"
---

# P9000AG7 Debug

> 本 skill 支持按需加载。先读索引；只展开命中章节。

## 索引 & 关键词

| 场景 | 跳转 | 关键词 |
|------|------|--------|
| eth0/OCP 温度 No Reading | [→](#按需加载-eth0--ocp-no-reading) | `eth0_Temp` `OCP` `CPLD` `No Reading` `在位` |
| `lancfg2` / RMCP 623 / runtime=0 | [→](#按需加载-lancfg2--rmcp-623) | `lancfg2` `PrimaryRMCPPort` `RMCP 623` `runtime=0` `LANCfs` |
| lan-over-USB / channel 7 | [→](#按需加载-lancfg2--rmcp-623) | `usb0` `channel 7` `Ethindex 2` `LanIfccfg.ini` |
| Inb tool 是否被改 | [→](#按需加载-inb-tool-是否被改) | `InbUpdate` `Incorrect username or password` `fw_update_tool` `ipmitool` |
| 首次带内 IPMI 异常 | [→](#按需加载-首次带内-ipmi) | `Get Device ID command failed` `unexpected ID` `KCS` |
| Graphify / 代码背景分析 | [→](#按需加载-graphify--代码背景分析) | `Graphify` `graph.json` `docs/graphify-analysis` `sensor` `iecpack` `生成配置` `代码关系` |
| PSU OEM AC cycle | [→](#按需加载-psu-oem-ac-cycle) | `AC cycle` `0x3e 0x25` `PSU_AC_OFF` `always-on` `AC自动恢复` |
| 工单根因定位全流程（读单→判层→取证→结论） | [skill-issue-triage-p9](../../../common/skills/skill-issue-triage-p9/SKILL.md) | `根因定位` `工单` `issue triage` `四态` |
| 离线一键日志包分析 | onekey-log-analysis（先安装 BMC 市场依赖，按技能名称定位） | `onekey 分析` `日志包` `obmcdump` `四态判定` |
| 在线取证安全门/证据可信度 | bmc-runtime-triage（先安装 BMC 市场依赖，按技能名称定位） | `安全门` `证据门` `上机` `只读取证` |
| Track 工单拉取/回复/统计 | [skill-track-fetch](../../../common/skills/skill-track-fetch/SKILL.md) 等三件 | `拉工单` `track 附件` `回复 track` |
| 在线实机排查（访问约束/机台信息/一键日志/串口/FwInfo/通用限制） | [→](#按需加载-在线实机排查-rr13--p9500ag7) | `在线排查` `在线实测` `RR13` `RR12` `访问台账` `pass.md` `一键日志` `onekey` `CollectAllLog` `DownloadAllLog` `串口` `minicom` `ttyUSB` `Redfish` `session` `FwInfo` `正式版` `测试版` |
| 双 Flash 切换 | [→](#双-flash-切换rr13--p9500ag7) | `Flash 2` `flash2` `切换 Flash` `双镜像` `active image` `0x8f` |
| 通用避坑 | [→](#按需加载-避坑) | `netstat :::623` `strings rom.ima` `IOCTL to get IP failed` |

## [按需加载] eth0 / OCP No Reading

仅当问题涉及 P9500AG7 的 eth0 温度、OCP 在位或已知 CPLD 现象时读取：

`/bmc/joshua/P9000AG7/docs/NIC_OCP_No_Reading_Known_Issue.md`

先核实机型、目标分支及运行镜像，再解释 sensor 与设备索引的映射。
图谱缺少 branch/commit 时仅作导航，不把当前工作树映射当成运行态事实。

## [按需加载] Graphify / 代码背景分析

按需读取：仅当问题需要代码结构、文件关系、生成配置、sensor、iecpack 或跨模块背景分析时读取。

优先入口（若已随 MR 合入）：

```text
P9000AG7/docs/graphify-analysis/README.md
P9000AG7/docs/graphify-analysis/graph-metadata.json
P9000AG7/docs/graphify-analysis/graph.json
P9000AG7/docs/graphify-analysis/converted/
P9000AG7/docs/graphify-analysis/sensor/GRAPH_REPORT.md
P9000AG7/docs/graphify-analysis/iecpack/ENHANCED_REPORT.md
```

本地未合入时的临时入口：

```text
P9000AG7/graphify-out/converted/
P9000AG7/docs/graphify-sensor/graphify-out/GRAPH_REPORT.md
P9000AG7/packages/iecpack/packages/graphify-out/ENHANCED_REPORT.md
P9000AG7/packages/iecpack/packages/graphify-out/summary.txt
P9000AG7/packages/iecpack/packages/graphify-out/graph.json
```

使用规则：

1. 先读 `README.md` / `GRAPH_REPORT.md` / `ENHANCED_REPORT.md` / `summary.txt`，再决定是否查 `graph.json`。
2. 不要直接整文件读取 `graph.json`；用 `rg`、`jq`、`head`、`sed` 按关键词/节点名缩小范围。
3. 若 `graph-metadata.json` 的 source baseline 与当前分支差距较大，结论标注“图谱可能过期”，再用源码验证。
4. Graphify 只能加速定位和形成假设，最终结论仍需源码、日志或实测闭环。

## [按需加载] lancfg2 / RMCP 623

按需读取：仅当问题涉及 `lancfg2`、`PrimaryRMCPPort`、RMCP 623、runtime=0、lan-over-USB、`usb0`、channel 7 时读取。

先分三层，勿混：

1. 源码默认：`lancfg2.c` 的 `623` 只在 key 缺失时用。
2. 持久化：`/conf/BMC1/lancfg2.ini` 优先。
3. runtime：`Get LAN` 读 `pBMCInfo->LANCfs[EthIndex]`。

`usb0` → channel 7 / Ethindex 2。故 channel 7 RMCP 看 `LANCfs[2].PrimaryRMCPPort`。

### 先查

> **凭据纪律（runtime-triage 门 3）**：下例是历史现场存档命令，密码来自台账；当前执行时改用受控方式——`export SSHPASS=<台账密码>` 后用 `sshpass -e`，或由用户交互认证；严禁在聊天/命令行/日志回显或落盘密码。`StrictHostKeyChecking=no` 仅限历史存档；新接入按门 2（核对指纹 + yes/临时 known_hosts）。

```bash
rtk run "sshpass -e ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null sysadmin@192.0.2.7 'cat /proc/ractrends/Helper/FwInfo 2>/dev/null || true'"

rtk run "sshpass -e ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null sysadmin@192.0.2.7 'echo ===conf===; grep -n \"^PrimaryRMCPPort=\" /conf/BMC1/lancfg2.ini; echo ===bkupconf===; grep -n \"^PrimaryRMCPPort=\" /bkupconf/BMC1/lancfg2.ini; echo ===golden===; find /var/goldenconf /var/goldenbkupconf -name lancfg2.ini -print -exec grep -n \"^PrimaryRMCPPort=\" {} \\; 2>/dev/null'"

rtk run "sshpass -e ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null sysadmin@192.0.2.7 'sed -n \"6,22p\" /conf/BMC1/LanIfccfg.ini'"
```

### 2026-06-26 定论

现象：源码是 `623`，新固件已运行，runtime 仍是 `0`。

证据：

```text
/conf/BMC1/lancfg2.ini: PrimaryRMCPPort=0
/bkupconf/BMC1/lancfg2.ini: PrimaryRMCPPort=0
/var/goldenconf/BMC1/lancfg2.ini: PrimaryRMCPPort=0
/var/goldenbkupconf/BMC1/lancfg2.ini: PrimaryRMCPPort=0
```

根因：保留配置覆盖。`rsync-golden-includes` 保留：

```text
BMC1/LanIfccfg.ini
BMC1/lancfg*.ini
```

用户恢复出厂后 in-band update 可用。结论闭环。

### 勿先追

- PRJ / 版本号。
- image 没编进。
- ARP / kernel / DTB。

## [按需加载] Inb tool 是否被改

按需读取：仅当用户怀疑 Inb tool、脚本被改、或报 `Incorrect username or password` 时读取。

比对四份：

1. 本地 `fw_update_tool/`。
2. `P9000AG7/tools/InbUpdateTool/`。
3. release 包。
4. Host OS 实际执行副本。

看：`md5sum`、`diff -ru`、`-U/-P`、`lanplus`、`usb0`、`169.254`、`curl`、`ipmitool raw`。

## [按需加载] 首次带内 IPMI

适用于 Host 启动后首次带内命令报错、再次执行正常，或出现 `Get Device ID command failed` / `unexpected ID`。

1. **先定层**：查现场 OS、ipmitool 版本和接口，定位该版本打印错误的位置。分开记录 KCS 帧的 NetFn、Cmd、完成码，驱动交付的消息，以及工具显示、业务结果和退出码。例如 `1c 01 00` 中 `1c` 是应答 NetFn/LUN，`00` 才是完成码。
2. **先做反证**：用同次查询的原始应答和 Host 收包（类型、编号、命令、数据和时间顺序），区分“BMC 返回失败”和“工具收到了非应答消息”。优先用已有日志和匹配版本的源码；缺证时说明缺哪一端，用户明确授权后才补实机取证。
3. **确认新启动**：实验记录重启前后 `boot_id`，仅在 ID 变化后采首条和第二条；此前不以带内 IPMI 命令探活。旧启动或无法确认首条的样本作废，不计“不复现”。需要区分工具初始化查询与业务结果时，用不同的业务命令对照。
4. **定因门槛**：同一轮证据要解释两个报错、真正的应答和第二次结果。涉及版本时，对照实际工具版本的行为，区分触发条件与误处理原因。跨机现象仅作旁证；原现场版本或收包缺失时，结论仅覆盖已验证环境。

## [按需加载] PSU OEM AC cycle

按需读取：用户要求 AC cycle、PSU 控制断电、验证 AC 自动恢复，或出现 `Power Restore Policy: always-on` 但 Host 未自动上电时。

### 协议依据

P9500AG7 源码定义：

```text
NetFn: 0x3E
Cmd:   0x25 (CMD_IEC_OEM_SET_AC_MODE)
Data0: PSU index, 0x00=PSU0, 0x01=PSU1, 0xFF=all PSU
Data1: 0xFC=设置 AC off 模式，0xFD=确认 AC off
Data2: 0x00=10s, 0x01=20s, 0x02=30s 自动上电延迟；省略时默认10s
```

关键源码：

```text
packages/iecpack/packages/common/packages/iecoemcmdheader-src/data/iec_oem_cmd.h
packages/iecpack/packages/common/packages/libipmiiecoemcmd-src/data/iec_oem_cmd.c
packages/iecpack/packages/common/packages/libipmiiecoemcmd-src/data/iec_func_cmd.c
packages/iecpack/packages/pdk/packages/libipmiiecpdk-src/data/iec_psu_device.c
```

执行 all-PSU、10秒恢复的两阶段命令：

```bash
ipmitool -I lanplus -H "$BMC_IP" -U "$BMC_USER" -E raw 0x3e 0x25 0xff 0xfc 0x00
ipmitool -I lanplus -H "$BMC_IP" -U "$BMC_USER" -E raw 0x3e 0x25 0xff 0xfd
```

第二条确认命令必须在第一条之后60秒内执行。第一阶段向PSU写 `TON_DELAY` 和 `ON_OFF_CONFIG=0x48`；确认阶段写 `OPERATION=0x40`。GPU Box AC同步代码当前位于 `#if 0`，不会因Box离线阻止Host命令。

### 安全边界

1. 这是有破坏性的真实电源转换，可能同时中断BMC/IPMI和Host；执行前必须获得用户授权并准备外部恢复通道。
2. 一次只执行一个 cycle。set/confirm 返回成功后，即使采集脚本报错，也禁止直接重发命令；先查动作证据和当前电源状态。
3. Completion Code正常只证明命令被接受，不证明发生了断电或自动恢复。
4. 必须观察至少一个转换证据：BMC/IPMI不可达、power query不可达/非on、SDR查询不可达，或Sensor状态明显变化。
5. 必须做有界恢复验证：Firmware Revision、chassis power、完整SDR名称/状态和SEL。动态读值变化不要求字节相等，但不能丢Sensor或产生最终状态回归。
6. 手动 `chassis power on` 只算环境恢复，不能覆盖AC自动恢复用例的FAIL。

### 2026-09-04 实测记录

在 `192.0.2.7`、BMC 1.09.00 上执行3次相同的 all-PSU 10秒AC模拟：

- Cycle 1、2：观察到BMC/IPMI中断，随后自动恢复Host power on，最终172个Sensor状态恢复。
- Cycle 3：set/confirm均成功并观察到SDR超时，但Host长期保持off；`Power Restore Policy: always-on`，`Last Power Event: ac-failed`，需要一次手动power on，随后172个Sensor恢复。
- 结论：该轮AC自动恢复为2/3，不能写成3/3 PASS。
- 证据：`/bmc/joshua/P9000s/test/v109/test-evidence-20260904/release-1.09/ac/`。

## [按需加载] 在线实机排查（RR13 / P9500AG7）

按需读取：仅在需要登录在线机台、HOST OS、串口或执行远程采集时读取本节。合并自 common `skill-debug-issue`，认证与机台信息以 访问台账（私有访问台账，公开发布不包含） 为唯一来源；本节不重复维护机台清单。

> **方法论路由头（2026-11-30）**：本节是机台特化速查（地址/账号/本项目坑），接入安全门与证据纪律以 bmc-runtime-triage（先安装 BMC 市场依赖，按技能名称定位） 为准：接入六层验证（用户确认≠台账≠可达≠TCP≠认证≠tty 映射）、证据可信度五项门（journal 覆盖窗口/限流/时钟/SEL 完整性，下结论前必查）、变更前固定证据（journal/coredump/进程状态）。两者冲突时以 runtime-triage 为准；工单总流程入口见 [skill-issue-triage-p9](../../../common/skills/skill-issue-triage-p9/SKILL.md)。

### 访问与认证约束

1. Web/Redfish/IPMI 与 SSH 账号必须区分；机台账密（串口/SSH/IPMI/OS 各列）以 访问台账（私有访问台账，公开发布不包含） 的 `机台信息表` 为唯一来源，按需读取，不在 SKILL.md、命令回显、落盘日志或聊天中复制密码。不同机台不得猜测或轮试密码；IPMI 优先 `ipmitool ... -E` 从环境变量取密码，`-P` 明文传参仅限临时调试且不得进入日志。AMI Security、Redmine、Gerrit、Track 等服务器入口也在台账 `认证来源`/`服务器入口` 节，对应流程分别走 `skill-bmc-cve-analysis`、`skill-redmine`、`skill-track-handler`，本 skill 不重复维护。
2. 串口设备使用前必须现场探测 `ls -l /dev/ttyUSB*` 与占用；有 `dialout` 权限时不调用 sudo，不停止其他人的采集进程。
3. `ping`/TCP 22 通、SSH 报 `Permission denied (publickey,password)` 时，结论只能是“认证失败”，不是“目标不可达”；先 `ssh -vvv -o BatchMode=yes` 确认服务端认证方式。`REMOTE HOST IDENTIFICATION HAS CHANGED` 时先核对主机指纹，与预期基线一致才 `ssh-keygen -f ~/.ssh/known_hosts -R <ip>` 重建（runtime-triage 门 2 口径：不自动接受新密钥；确需收录时用 `StrictHostKeyChecking=yes` + 用户确认的新指纹临时 known_hosts；`accept-new` 仅限用户当轮明确授权的首次接入测试机），禁止删本机私钥或远端 authorized_keys。
4. 本仓库暂无 `bmc_exec.py` 统一工具；非交互执行用 `ssh` + 显式参数，输出统一经 `rtk run '...'` 缩减。需要持续交互 shell 或 SFTP 时可用 Python `paramiko`，必须 `look_for_keys=False, allow_agent=False`（否则部分 BMC sshd 在公钥握手阶段挂起）。
5. 返回“终端命令已取消 - 需要敏感信息输入”时，记为工具安全取消（不是认证失败/网络不通）；确需交互时由用户在可见终端操作。
6. **确认根因后再讨论修复，获得明确授权后再改源码。**

### 机台信息与 FwInfo（只读采集）

帐号/IP 从 访问台账（私有访问台账，公开发布不包含） `机台信息表` 取。RR13 / P9500AG7 快速命令（RR13 BMC=`192.0.2.3`，Host=`192.0.2.5`；RR12 BMC=`192.0.2.10`，Host=`192.0.2.11`）：

```bash
# BMC 固件版本（在线直读，最快）— <账号>/<密码>见台账 SSH账密列
ssh <BMC SSH 账号>@<BMC IP> 'cat /proc/ractrends/Helper/FwInfo'
# HOST OS KCS 查 BMC IP/网络（在目标 Host 本地执行，不需要带外 IPMI 凭据；Host 账号见台账 OS账密列）
hostname; uname -a; ip -brief address; ipmitool -I open lan print
```

关键字段：`FW_VERSION`、`FW_DATE`、`FW_BUILDTIME`（UTC）。`FW_DATE` + `FW_BUILDTIME` 对比 release commit 与本地产物 mtime，判正式版/测试版并验证是否已刷入。

### 双 Flash 切换（RR13 / P9500AG7）

用户要求切到 Flash 2 时，先复用本节已验证协议和历史证据；其他平台需另行核对源码。依据 `AMIDualImageSupport()`：`SETFWBOOTSELECTOR=0x01` 设置启动侧后调用 `ColdReset()`，`GETCURACTIVEIMG=0x07` 查询实际运行侧。

1. 核对目标、授权和台账中的 IPMI 账号；通过短生命周期 `IPMI_PASSWORD` 与 `-E` 认证，不把密码写进命令或日志。切换前记录活动镜像、`mc info` 和 Host 电源状态。
2. 只查询活动侧；若已经返回 `02`，无需再次切换或重启：

	```bash
	ipmitool -I lanplus -H <BMC_IP> -U <IPMI_USER> -E raw 0x32 0x8f 0x07
	```

3. 用户授权后，选择 Image 2；处理器已包含 BMC 冷复位流程，不另发 `mc reset cold`，不操作 Host 电源：

	```bash
	ipmitool -I lanplus -H <BMC_IP> -U <IPMI_USER> -E raw 0x32 0x8f 0x01 0x02
	```

4. 空响应或 Completion Code `00` 只证明请求被接受。限时等待管理服务恢复，再查询以下状态；不能停在“已发送命令”，也不能因恢复较慢重复发切换命令。超时则保留失败证据，查启动日志或获准的串口：

	```bash
	ipmitool -I lanplus -H <BMC_IP> -U <IPMI_USER> -E raw 0x32 0x8f 0x07
	ipmitool -I lanplus -H <BMC_IP> -U <IPMI_USER> -E mc info
	ipmitool -I lanplus -H <BMC_IP> -U <IPMI_USER> -E chassis power status
	```

5. **验收以活动镜像回读 `02` 为准**，同时核对目标侧版本和切换前后的 Host 电源状态；SSH 可用时补采 `FwInfo` 的构建日期、时间。版本号本身不能判断运行侧，`FwInfo1/FwInfo2` 也只说明各侧镜像信息。

踩坑：`FwUploadSelector` 是上传目标，不是实际活动侧；不能从 `0x94/0x95/0x9c/0x9d` 的成功返回推断完成切区，更不能轮试不明语义的 OEM 写命令。先前失败正是把“命令被接受”误判成“已从另一侧启动”。

2026-12-03 RR13 实测：从 `Image 1 / 1.08` 切到 `Image 2 / 1.09`，活动镜像查询返回 `02`，本轮用户再次确认切换成功。该记录仅证明切区成功，不代表已刷入新测试包或缺陷验证通过。

### 一键日志（Onekey Log）

1. 先建 Redfish session → `CollectAllLog` 触发 → 轮询其 `Status`（1=收集中，0=完成）→ 等 web service 恢复（30–60s，refused 属正常）→ 重新建 session → `DownloadAllLog` 下载 ZIP → 删 session。
2. 日志包解压后优先看：`IEC_Diag/Development/proc/FwInfo`、`log/extlog/audit.log`、`var/racsessioninfo`、`log/log/err.log`。
3. lan-over-USB 带内一键日志走 Web API（`/api/session` + Cookie + `X-CSRF-TOKEN`），不优先走 Redfish。
4. SEL 不记录进程重启；重启时刻从 `/extlog/audit.log` 的 PID 变化时间戳推导。

### 串口访问

1. 本项目 RR12/RR13 的 BMC 串口都接在 **HOST OS 的 USB**（台账 `串口位置` 列，标 `OS USB`）：先按台账 `OS账密` 列 SSH 登录 Host，再现场探测 `ls -l /dev/ttyUSB*` 与占用，然后 `minicom -o -D <TTY_DEV>` / `screen <TTY_DEV> 115200` / `cu -l <TTY_DEV> -s 115200`。串口账号见台账 `串口账密` 列（RR13 与 BMC SSH 同为 `sysadmin`，RR12 为 `admin`，密码各看台账，勿跨机复用）。
2. 状态判断：`login:` 则输入台账内串口账号密码；`~ #` 直接执行；不确定先 `id`。恢复 BMC SSH 密码：`passwd sysadmin`。
3. 一切在线测试（尤其压测、复现、后台任务）必须保存带时间戳的串口 log，至少两份：Host 上的原始采集文件 + 本地带时间戳 log；无时间戳串口日志视为监控链路不完整。

### 通用限制与避坑（在线相关）

1. **Redfish 必须用 HTTP 80**；本项目 HTTPS 443 会 RemoteDisconnected。
2. 每次操作完必须删 session；session 残留类问题专项排查。
3. BMC `/conf` 权限 `--x--x--x`：`ls` 列不出但知道文件名可直接 `cat`。
4. BMC 本机 `syslog`/`messages` 通常为空——这是**机器事实**，不是"无异常"结论：判定前先过 bmc-runtime-triage（先安装 BMC 市场依赖，按技能名称定位） 证据可信度五项门（覆盖窗口/限流/时钟/采集完整性；"包里没有"≠"没发生"），进程状态看 `ps`、`/proc`，日志看 `/extlog/audit*`、`/conf/audit*`、`/var/log/log/err.log`、`/tmp/rfdbg.log`。
5. AC cycle / 上电类实验前，先确有独立带外恢复通道，不依赖待测 Host 自己的 SSH 会话恢复；变更前按 runtime-triage 门 4 先固定可丢失证据（journal/coredump/进程 fd）。

### core dump / RFDBG（按需展开）

- core pattern 复核 `/proc/sys/kernel/core_pattern`，SFTP 拉取 `/tmp/core.*`，ARM 环境用 gdb 看 `bt`；信号类型区分 SIGSEGV/SIGABRT。
- RFDBG 日志在 `/tmp/rfdbg.log`，打点含 racsession 时序，用于 session 创建/删除/孤儿清理定位。

## [按需加载] 避坑

按需读取：仅当证据互相冲突或工具输出迷惑时读取。

- `netstat :::623` 不证明 channel 7 在 623；可能是别的 LAN channel。
- `strings rom.ima` 无结果，不证明 image 无配置；可能在 squashfs 的 `libipmipar.so` 生成逻辑里。
- BMC 本机 `ipmitool` 报 `IOCTL to get IP failed`，不可单独判定 IPMI server 失败。