# 车载日志问题定位 Skill（vehicle-log-triage）

> 状态：可用（v1.0，2026-11-30）。
> 把“给问题时间 + 现象 + 日志 → 分层定位 → 责任判定 → 六字段总结”固化成一个可复用的 Skill，给测试同事用。

## 一句话

你只要把**问题发生时间、现象描述、日志**丢给 AI，它会：

1. 先做接案确认（缺什么日志会直接问）
2. 对齐 PC / 设备 RTC / 抓包三套时钟
3. 按时间窗切片、分层排查（物理 → TCP → 协议 → 业务状态机 → 平台）
4. 拿成功/失败两次做对照，找出唯一差异
5. 输出时间线、证据链、定界结论、未闭环项
6. 自动生成“现象/影响/定位/根因/解决/复盘”六字段总结表

## 目录结构

```
vehicle-log-triage/
├─ SKILL.md                  # 技能入口：硬门槛、五步流程、指认表、开场确认
├─ README.md                 # 本文件
├─ references/
│  ├─ log-playbook.md        # 日志类型、时钟对齐、关键词表、切片方法
│  ├─ protocol-quickref.md   # 808/1078/AEB-EDR/OTA 速查
│  ├─ patterns.md            # 12 类故障模式：指纹 → 验证 → 结论措辞
│  ├─ case-studies.md        # 三个实战案例（EDR/OTA/流媒体）
│  └─ report-templates.md    # 分析报告 + 六字段 + 面试讲法模板
└─ scripts/
   ├─ rtf_to_text.py         # 串口 trace RTF → 文本
   ├─ log_window.py          # 大日志按时间窗切片 + 关键词 + 统计
   ├─ pcap_triage.py         # pcap 会话总览 / TCP 流重组 + 帧链断点
   └─ make_case_xlsx.py      # 生成/追加六字段总结表
```

## 安装

### 方式 A：DSH 用户技能（推荐，AI 自动加载）

```powershell
# 1) 把整个 vehicle-log-triage 文件夹放到用户技能目录
$src = 'D:\work\skills\vehicle-log-triage'
$dst = "$env:USERPROFILE\.dsh\skills\vehicle-log-triage"
New-Item -ItemType Junction -Path $dst -Target $src   # 目录已存在时用 Move-Item

# 2) 重开一个 DSH 会话，问一句“日志分析怎么做”能看到这个技能即安装成功
```

> 本机已有 `test-case-review-cv` 用的就是 junction 方式：技能真实目录放工作区、`.dsh\skills` 下放链接，方便 git 管理。

### 方式 B：直接在 DSH 里用

把文件夹路径告诉 AI（或让它读 `SKILL.md`），按里面的流程走即可，不安装也能用。

### 方式 C：不装 DSH，只用脚本

三个日志/pcap 脚本是纯标准库，任何装了 Python 3.9+ 的电脑都能直接跑：

```powershell
python scripts/rtf_to_text.py 串口日志.rtf out.txt
python scripts/log_window.py 系统日志.log --start 13:39:00 --end 13:42:00 --grep "AS:|Edr"
python scripts/pcap_triage.py summary 抓包.pcap
```

## 依赖

| 组件 | 要求 |
|---|---|
| Python | 3.9+ |
| `rtf_to_text.py` / `log_window.py` / `pcap_triage.py` | 标准库，无第三方依赖 |
| `make_case_xlsx.py` | `openpyxl`（`pip install openpyxl`） |

## 5 分钟上手

1. 建案件目录：`cases/20261124-aeb-edr/`，把原始 rtf/log/pcap 放进 `raw/`。
2. 转文本 + 切片：

```powershell
python scripts/rtf_to_text.py raw/trace.rtf txt/trace.txt
python scripts/log_window.py raw/system.log --start 13:39:00 --end 13:45:00 --grep "AS:|Edr|UpFile" --out txt/win.txt
```

3. 让 AI（或自己）按 `SKILL.md` 第 3 节五步走：时钟对齐 → 分层 → 对照 → 结论。
4. 抓包分析：

```powershell
python scripts/pcap_triage.py summary raw/aeb.pcap
python scripts/pcap_triage.py frames raw/aeb.pcap --src 192.0.2.10 --dst 192.0.2.4 --dport 7789 --sync 3a4f3a40 --len-offset 4 --len-size 3 --len-extra 4
```

5. 生成六字段总结：

```powershell
python scripts/make_case_xlsx.py --write-template txt/case.json   # 先生成模板
# 填完后
python scripts/make_case_xlsx.py --out cases/问题总结.xlsx --json txt/case.json
python scripts/make_case_xlsx.py --out cases/问题总结.xlsx --json txt/case.json --append
```

## 自检（验证脚本可用）

```powershell
# RTF 转换：能输出行数即为正常
python scripts/rtf_to_text.py 任意串口日志.rtf out.txt

# pcap 帧链自检（自带一个合成样例：最后一个帧故意不完整）
python scripts/pcap_triage.py summary assets/sample.pcap
python scripts/pcap_triage.py frames assets/sample.pcap --src 192.0.2.10 --dst 192.0.2.4 --dport 7789 --sync 3a4f3a40 --len-offset 4 --len-size 3 --len-extra 4
# 期望看到：LAST FRAME INCOMPLETE: declared=55 received=25 missing=30

# 六字段表自检
python scripts/make_case_xlsx.py --out test.xlsx --json assets/case-template.json
```

## 如何扩展（团队共建）

| 想加什么 | 加在哪 |
|---|---|
| 新的故障模式 | `references/patterns.md` 末尾按 P13/P14… 续写（指纹/验证/措辞三段） |
| 新的协议或端口 | `references/protocol-quickref.md`，**标明“本项目观察值”** |
| 新的实战案例 | `references/case-studies.md`，按“现象/定位/结论/复盘要点”写 |
| 新的日志关键词 | `references/log-playbook.md` 第 4 节 |
| 新的脚本 | `scripts/`，并在 `SKILL.md` 第 5 节和本 README 登记 |

## 给同事的两种交付方式

1. **压缩包**：把 `vehicle-log-triage/` 打包成 zip 发过去，对方解压后按“方式 A/B/C”使用。
2. **git**：把 `skills/` 目录纳入仓库，同事 clone 后建 junction 即可，升级只 pull。

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-11-30 | 首版：五步流程、12 类故障模式、3 个实战案例、4 个脚本 |
