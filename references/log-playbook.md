# 日志手册：类型、时钟对齐、切片与关键词

## 1. 四类日志与它们各自的“真相”

| 日志 | 典型来源 | 时间基准 | 能回答什么 | 不能回答什么 |
|---|---|---|---|---|
| 串口 trace（`.rtf`） | 串口监控工具（`命令7A` 帧） | PC 时间（接收时刻） | 设备内部模块的状态、回调、错误（信息量最大） | 网络/平台侧发生了什么 |
| 系统日志（SecureCRT `.log`） | 设备调试串口 | 行首 = PC 时间；行内 = 设备 RTC | 设备完整运行日志、HTTP/TCP 连接、业务模块 | 设备内部 trace 细节（可能只在另一路串口） |
| pcap | 设备本机 tcpdump / 交换机镜像 | 抓包设备时钟 | 链路上真实收发的字节、重传、窗口、谁先断开 | 应用层为什么这么做 |
| 平台日志 | 平台/服务端 | 服务器时间 | 平台收到什么、回什么码、会话是否建立 | 设备内部状态 |

> 三份日志的时间基准可能都不一致，**先对齐再分析**。

## 2. 时钟对齐三步法

1. **找一个同一事件在三份日志里都出现的时间点**
   - 例：TCP accept、消息收发、文件保存、告警触发。
2. **用两个时间戳求偏移**：`偏移 = PC 时间 - 设备时间`。
   - 例：系统日志 `[13:46:36] 2026-11-24 13:39:52` → 设备比 PC 慢 6m44s。
   - 例：`@T=13:198` 在 11:31:14 与 trace 的 09:31:14 对齐。
3. **验证偏移是否稳定**：设备可能被 GPS/NTP 校时、重启后 RTC 归零。
   - 偏移突然变小 = 校时了；`@T` 归零 = 重启了。
   - 两个时间段偏移不同时，**分段对齐**，不要用一个偏移套全程。

### 三条常用判据

- `@T` 是模块运行时长（秒），`@T` 变小/归零 = 模块重启。
- 设备 RTC 可能与 PC 差几秒到数分钟，且**重启后会变**。
- pcap 的抓包时钟也可能与 PC 差 1~3 秒，用 TCP 事件对齐。

## 3. 时间窗切片

```powershell
# RTF → 文本
python scripts/rtf_to_text.py raw/trace.rtf txt/trace.txt

# 系统日志切窗 + 关键词
python scripts/log_window.py raw/system.log --start 13:39:00 --end 13:42:00 --grep "AS:|Edr|UpFile" --out txt/win.txt

# 只要每分钟条数，判断设备是否“卡住不说话”
python scripts/log_window.py raw/system.log --start 13:39:00 --end 13:42:00 --stats
```

原则：

- 先切“问题前 2 分钟 ~ 问题后 5 分钟”，不够再扩。
- 大日志（几十 MB）必须流式读取，不要整份读入内存。
- 切片结果落盘，报告里引用**行号 + 原文**。

## 4. 常用关键词表（按业务）

> 关键词是“引子”，不是结论；命中后要回到上下文看整条链路。

### 平台通信（JT/T 808）

| 关键词 | 含义 |
|---|---|
| `Receive 0X8xxx` / `Recv Group` | 收到平台下行消息（8 开头） |
| `commom rsp` / `TrySendCommProtocolCommonRsp` | 终端通用应答 0x0001 |
| `OnJTT1078 MsgId` / `DecodeJTT1078` | 收到 1078 消息 |
| `WhiteList` / `white list` | 平台 IP 白名单校验 |
| `0x0108` / `升级结果` | 终端升级结果通知 |

### AEB / EDR

| 关键词 | 含义 |
|---|---|
| `DstAebDataParser` | EDR 流解析器 |
| `tryParse: incomplete frame, need:X, have:Y` | 帧没拼满（看差多少） |
| `clearTimeoutData` / `no header found` / `msgLength too large` | 解析器放弃的**结果** |
| `aeb recv complete` / `total:` | 完整收完 |
| `SaveAebFile` / `TotalPack` | 落盘 |

### OTA 升级

| 关键词 | 含义 |
|---|---|
| `Receive 0X8108` | 收到升级任务 |
| `uOtaStep` / `uOtaState` | OTA 状态机 |
| `downloadFinishHandler: rst:… stateCode:…` | HTTP 下载回调（206 常见于 Range 请求） |
| `upgrade_method` / `file_download_url` / `package_size` | 解析出的升级参数 |
| `OutQaMsg` / `RevQaMsg` / `ParseUpdateNotify` | 与 UI 的确认弹窗交互 |
| `payload parse fail` / `gbk utf8 invalid` | UI 消息解析失败（关键！） |

### 附件上传 / 流媒体

| 关键词 | 含义 |
|---|---|
| `Js: UpFileList` / `UpFileInfo` / `UpFileData` | 附件上传状态机 |
| `OnUpFileDataEnd` / `NotifyOver` | 单文件结束/平台确认 |
| `MmstBb: Real: start` / `Hist: Play: start` | 1078 实时/回放开始 |
| `Link: Main: Conn: ok` / `discon` | 流媒体 TCP 连接/断开 |
| `errno=104/115/107` | RST / 对端关闭 / 未连接 |
| `hist_send_media_data` / `OnDelFetchOneFrame` | 回放取流发送 |

## 5. 看日志的顺序建议

1. 先看**最后一条错误**，再往前找**第一现场**（同一链路的第一次异常）。
2. 看业务状态机（step/state）停在哪个值，查它的前置条件。
3. 看“等待”类日志（`Wait Recv`、`incomplete`、`wait ack`）——等什么、等多久、超时做什么。
4. 看配置/版本/文件大小这类**静态量**有没有变化。
5. 最后才看传输层（pcap），验证“业务层说的收发”是否真的发生。
