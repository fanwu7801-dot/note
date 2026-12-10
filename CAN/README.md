# CAN、ISO-TP 与 UDS 学习导航

这组笔记从 CAN 单帧通信出发，逐步介绍长报文传输、诊断服务、故障码和
刷写流程。CAN、ISO-TP、UDS 是不同层次；学会逐层拆解，比背一串十六进制
更有用。

![CAN、ISO-TP、UDS 的协议分层与两端通信](diagnostic-assets/diagnostic-stack.png)

## 1. 建议阅读顺序

| 顺序 | 笔记 | 读完应能回答 |
| --- | --- | --- |
| 0 | [CAN 通信与经典帧详解](00_CAN通讯.md) | 怎样逐位拆开标准 / 扩展帧、CRC、填充与 ACK？ |
| 1 | [ISO-TP 传输协议](01_ISO-TP传输协议.md) | 长消息如何分段、流控、重组？ |
| 2 | [UDS 诊断基础](02_UDS诊断基础.md) | SID、DID、请求与响应如何区分？ |
| 3 | [UDS 会话安全与 NRC](03_UDS会话安全与NRC.md) | 为什么当前状态不能执行服务？ |
| 4 | [DTC 故障诊断](04_DTC故障诊断.md) | 故障事件怎样变成可读取的 DTC？ |
| 5 | [UDS 刷写流程](05_UDS刷写流程.md) | 固件数据传输与升级生效有什么区别？ |
| 6 | [诊断抓包实例](06_诊断抓包实例.md) | 如何从原始帧还原一次诊断事务？ |

想先弄懂“经典 CAN 帧里面到底有什么”，从基础篇第 3 节开始：
标准字段 → 两字节完整例子 → 填充 → CRC → ACK / EOF → 扩展与远程格式。
配套 [经典帧图源](classic-frame-assets/classic-can-frames.drawio) 和
[可运行位流算例](examples/classic_can_frame.py) 可以边读边核对。

01～06 已按初学者的阅读过程展开。建议先看每节的图和读图说明，再自己
拆一遍报文，最后核对计算和练习答案：

| 笔记 | 本轮新增的重点算例 | 读完可自己复算 |
| --- | --- | --- |
| ISO-TP | 20 / 24 字节、BS=2、SN 回卷 | 几个 CF、几次 FC、最后取几字节 |
| UDS 基础 | F1A0 返回 ASCII 1.0 | PCI、SID、DID、记录和填充各在哪 |
| 会话安全 | 50 03 00 32 01 F4、0x78 | 时间单位、继续等还是重试 |
| DTC | 通信超时去抖、跨三个运行周期 | 50、27、2F、28 的位变化和掩码筛选 |
| 刷写 | 最大块长 16、40 字节分块 | 14+14+12，BSC 与 CF SN 的区别 |
| 抓包 | 六个场景、七张完整报文表 | 从原始 CAN 到完整 UDS，再判断结果 |

协议说明、状态转换与抓包案例的小节均配图，配图是教学示意。
章内引用的 ID、阈值、数据和时刻统一按本页约定或该处明确声明的教学条件解释。

## 2. 先建立三个边界

| 观察结果 | 能证明什么 | 仍需继续确认 |
| --- | --- | --- |
| CAN 发送完成且得到 ACK | 有其他参与节点正确接收了链路帧 | 谁接收、是否执行 |
| ISO-TP 接收完成 | 一份完整载荷已重组 | SID、参数和业务结果 |
| UDS 最终响应匹配请求 | 服务器报告了该项服务结果 | 物理动作、重启版本或实车效果 |

ISO-TP 不只用于 UDS；UDS 也不只运行于 CAN。本文主线限定为 UDS on CAN，
后面提到“诊断载荷”时，通常指交给 ISO-TP 传输的一整份 UDS 消息。

## 3. 全套教学示例约定

除非章节另外注明，抓包例子统一使用以下假设：

| 配置项 | 教学配置 |
| --- | --- |
| CAN 类型 | 经典 CAN，11 位标准 ID |
| CAN 位速率 | 500 kbit/s，仅供算例使用 |
| ISO-TP 地址格式 | Normal，不占用额外地址字节 |
| 物理请求 ID | 0x700，Tester → ECU |
| 物理响应 ID | 0x708，ECU → Tester |
| 功能请求 ID | 0x7DF，仅在专门讨论功能寻址时使用 |
| CAN 数据长度 | 报文表统一列出 8 字节，未用部分填 0xAA |
| 示例 DID | 0xF190 为 VIN；0xF1A0 / 0xF1A1 为自定义教学数据 |
| 多帧示例 FC | 按每个案例列出的 BS、STmin 解读 |

这些 ID、填充字节、DID 0xF1A0 / 0xF1A1 的含义和时间值不是车型默认配置。
0xF190 的 17 字节 VIN 格式也不代表所有 ECU 都提供该 DID。
某个报文方向如果在发送 FC，发送方身份会与长载荷方向相反。

只列 UDS 载荷的代码块不包含 PCI 与填充；标有 CAN ID 的表格则列出实际
CAN 数据区。不要把两种表示法直接混用。

## 4. 版本与实现边界

- CAN FD 的单帧长度编码、最大载荷和帧长度不能直接套经典 CAN 算例。
- ISO-TP 的长长度 FF 编码、CAN FD SF 转义编码等取决于标准版本及实现。
- 物理 / 功能寻址描述目标范围；Normal / Extended / Mixed 描述地址格式。
- DTC 格式、服务支持、会话权限、恢复策略和刷写步骤由项目诊断规范确定。
- 本套是文档与教学示例，没有接入 MCU、诊断仪或实车，也不提供实际
  seed/key、刷写地址和车型 RID。

## 5. 文档对应的软件边界

| 类别 | 典型内容 |
| --- | --- |
| cfg | 协议版本、ID 对、寻址、缓冲区容量、超时与服务权限配置 |
| ctx | 收发进度、CF 序号、会话状态、内部计时、当前刷写步骤 |
| data | 完整请求 / 响应、诊断结果、DTC 和带有效性的状态快照 |
| ops | 发送诊断请求、接收帧、周期处理、取消事务、获取一致快照 |

传输层拥有分段与重组上下文，诊断层拥有会话与服务状态，存储 / Boot 层
拥有写入与启动策略。应用不应通过修改私有状态跨过这些接口。

## 6. 配图、原有笔记与资料

新增诊断配图位于 diagnostic-assets，提供 PNG、SVG，以及
[四页可编辑 draw.io 源文件](diagnostic-assets/can-diagnostics.drawio)。
图中箭头表示协议 / 消息关系，不是某块 PCB 的接线图。

逐节详解另外提供 44 张中文图和六份可编辑源文件。抓包篇会复用对应的字段、
流控与时间图，使同一个例子的不同视角保持一致：

| 图源 | 新增页数 |
| --- | --- |
| [ISO-TP 字节、寻址与流控](diagnostic-assets/detail-01-isotp.drawio) | 8 |
| [UDS 字段、响应与服务](diagnostic-assets/detail-02-uds-basics.drawio) | 7 |
| [会话、安全与异常恢复](diagnostic-assets/detail-03-session-security.drawio) | 6 |
| [DTC 去抖、状态与记录](diagnostic-assets/detail-04-dtc.drawio) | 9 |
| [下载、块计数与启动验收](diagnostic-assets/detail-05-flash.drawio) | 9 |
| [逐帧拆解与证据边界](diagnostic-assets/detail-06-capture.drawio) | 5 |

图源生成和预览验证方式见 [图源说明](图源说明.md)。本机未安装 draw.io
桌面 CLI；源文件以原生 XML 编写，PNG/SVG 预览由同一组图元生成，
没有声称经过 draw.io 桌面实际打开或导出。

可以继续阅读：

- [已有 UDS 基础长文](../UDS/02_UDS基础.md)。
- [已有 DTC 工程设计](../架构驱动应用/摩托车VCU架构/05_DTC协议设计.md)。
- [已有车型 UDS 笔记](../架构驱动应用/摩托车VCU架构/04_UDS协议.md)：
  包含历史项目路径，具体工程事实须重新核对。
- [XCP 学习导航](../XCP/00_XCP学习导航.md)：标定与测量方向。

本套文档于 2026-11-12 核对以下公开资料。未读取付费 ISO 标准全文，
以下公开说明和开源实现不能代替适用版本的标准条款与 OEM 规范。

2026-11-19 扩写时，重新访问 Linux ISO-TP 文档，并交叉核对 udsoncan 的
DiagnosticSessionControl、RequestDownload 和 ReadDTCInformation 公开实现。
这用于核对字段和解释，不替代产品的诊断规范或标准一致性测试。

| 资料 | 用途与边界 |
| --- | --- |
| [Linux 内核 ISO-TP 文档](https://docs.kernel.org/networking/iso15765-2.html) | 官方实现文档；寻址、帧类型、BS、STmin 及实现限制 |
| [udsoncan 服务文档](https://udsoncan.readthedocs.io/en/latest/udsoncan/services.html) | 开源实现参考；请求字段、响应解析和服务号 |
| [udsoncan 客户端文档](https://udsoncan.readthedocs.io/en/latest/udsoncan/client.html) | 开源实现参考；会话时间、响应等待及异常边界 |
| [会话响应解析源码](https://github.com/pylessard/python-udsoncan/blob/master/udsoncan/services/DiagnosticSessionControl.py) | 交叉核对 P2/P2* 字段、端序和单位 |
| [下载响应解析源码](https://github.com/pylessard/python-udsoncan/blob/master/udsoncan/services/RequestDownload.py) | 交叉核对最大块长字段长度和编码 |
| [DTC 读取解析源码](https://github.com/pylessard/python-udsoncan/blob/master/udsoncan/services/ReadDTCInformation.py) | 交叉核对子功能、支持掩码和记录解析结构 |
| [CiA 经典 CAN 说明](https://www.can-cia.org/can-knowledge/can-cc) | CAN 链路层与上层诊断的分工 |

规范定位：ISO 11898 定义 CAN；ISO 15765-2 定义 ISO-TP；
ISO 14229-1 定义 UDS 应用服务，ISO 14229-2 涉及会话层服务，
ISO 14229-3 涉及 UDS on CAN。具体年份和车辆诊断配置由项目确定。
