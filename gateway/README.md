# DS-K1T671M Python MQTT 网关

这是一个 Windows/Tkinter 边缘网关。它使用使用者自行准备的海康 HCNetSDK 登录 DS-K1T671M，接收门禁事件，再通过 MQTT 3.1.1/mTLS 把事件发给仓库中的 Java Broker；本地界面还可以管理设备人员、卡片和人脸照片，并直接显示设备实时视频。

## 1. 这是什么

- **HCNetSDK**：海康提供的原生 DLL。Python 使用 `ctypes` 描述 C 结构体并调用 DLL。
- **报警布防**：登录设备后建立一条实时事件接收关系。设备发生刷脸、刷卡等事件时，SDK 主动调用 Python 回调。
- **MQTT 网关**：把厂商专用事件转换成普通 UTF-8 JSON，并发布到 Broker。
- **Outbox**：保存在 `runtime/gateway.db` 中的待发送队列。短暂断网时消息不会立即丢失。
- **ISAPI透传**：通过已经登录的 HCNetSDK 会话把人员、卡片和人脸管理请求直接交给设备，不需要另外保存设备密码。
- **原生实时预览**：把 Tkinter 视频区域的 Windows 窗口句柄交给 `NET_DVR_RealPlay_V40`，由海康播放库直接绘制画面。

界面使用不依赖第三方主题库的柔和海康暗红控制台风格：暖灰白背景搭配低饱和暗红，顶部状态卡集中显示网关、设备、MQTT和deviceKey；远程开门位于浅红安全区域；事件按成功、警告、失败和普通操作分类着色；运行日志按级别着色。“清空界面日志”只清除当前文本框，不删除磁盘日志。

## 2. 为什么这样分层

设备回调来自 HCNetSDK 原生线程，Tkinter 只能由主线程操作，MQTT 又有自己的网络线程。如果三者互相直接调用，界面会卡死，C 指针也可能在回调结束后失效。

真实执行顺序是：

```text
Tkinter收集配置
→ 后台线程初始化SDK并登录设备
→ 根据设备序列号生成deviceKey
→ 启动MQTT与SQLite Outbox
→ 注册报警回调并布防
→ SDK回调复制结构体和图片字节
→ 事件线程解析、压缩图片、生成JSON
→ Outbox线程以QoS 0发布到8883
→ Tkinter主线程每100ms刷新事件和状态
```

## 3. 安全边界

- 默认设备地址使用文档示例值 `192.0.2.10:8000`，用户名为 `example-user`；请在界面中填写受控网络内的真实地址、用户名和密码。
- Broker 固定使用 `127.0.0.1:8883`。1883 在当前 Broker 中只读，发布会被断开。
- 设备密码、MQTT 密码、私钥密码和远程命令密钥不会写入配置或日志。
- 每次启动默认关闭 MQTT 远程开门和远程抓拍；两者使用同一条至少16个字符的HMAC密钥，但必须分别手动启用。
- 只实现一次性开门，不实现常开、常闭。
- 人员、卡片和人脸只允许在本机界面管理，不提供 MQTT 远程管理命令；人脸图片不进入 Broker、MySQL、Outbox或运行日志。
- 人员删除只支持按一个明确工号删除并二次确认；代码不提供“删除全部人员”入口。
- 主动抓拍默认只在内存中处理，不保存原始图片到磁盘；远程抓拍每5秒最多一次。
- 当前 Java Broker 会把完整 Payload 打到控制台。图片虽被压缩且通常只发送一条消息，但 Base64 仍会进入 Broker 日志和 MySQL，只适合受控学习环境。

## 4. MQTT 接口

设备登录后显示16位 `deviceKey`，并使用以下精确 Topic：

```text
hikvision/<deviceKey>/access/event/v1
hikvision/<deviceKey>/access/image/v1
hikvision/<deviceKey>/access/status/v1
hikvision/<deviceKey>/camera/capture/v1
hikvision/<deviceKey>/camera/capture/result/v1
hikvision/<deviceKey>/gateway/status/v1
hikvision/<deviceKey>/command/v1
hikvision/<deviceKey>/command/result/v1
```

Broker 只支持精确 Topic，所以不要订阅 `hikvision/+/...`。网关 Client ID 为 `hikgw-<deviceKey>`，正好不超过 Broker 的23字节限制。

门禁事件的 `eventName` 使用中文名称，例如“合法卡认证通过”“人脸认证通过”“门打开超时”。`majorCode` 和 `minorCode` 仍保留SDK原始数值，方便对照海康文档排错；暂未收录的事件会显示中文“未识别事件”并附带原始十六进制码，不会被丢弃。

Java Broker 的单条 MQTT 报文上限配置为256 KiB。网关为Topic和MQTT报文头保留1 KiB，因此每条JSON Payload必须小于255 KiB。图片最长边缩小到640像素，JPEG不超过96 KiB，转换后的Base64最多约128 KiB，所以正常只发送一条图片消息；分片机制仍然保留，未来图片超过单片容量时会自动拆分。事件图片使用 `eventId`，主动抓拍使用 `captureId`；消费者仍应结合 `chunkIndex`、`chunkCount` 和 `sha256` 处理消息，不能假定 `chunkCount` 永远为1。

### 4.1 自定义门禁事件发布 Topic

“自选订阅”页顶部可以填写门禁事件的自定义发布 Topic。留空时继续使用：

```text
hikvision/<deviceKey>/access/event/v1
```

运行中点击“保存并应用”会立即切换后续新事件；已经进入 SQLite Outbox 的消息保留原 Topic，不会被重写。该设置只改变门禁文本事件，图片、状态、命令和命令结果仍使用系统 Topic。为防止事件误入控制通道，自定义值不能等于图片、状态、命令或命令结果 Topic。

### 4.2 自选订阅

“自选订阅”页允许输入任意精确 Topic，并以 QoS 0 提交订阅或取消订阅：

1. 未启动时点击“订阅/保存”，Topic 会写入非敏感的 `config/settings.json`。
2. 启动网关后自动订阅全部已保存 Topic。
3. 运行时增加或移除 Topic，会立即向 Broker 提交 `SUBSCRIBE` 或 `UNSUBSCRIBE`。
4. MQTT 断线重连后，命令 Topic 和全部自选 Topic 都会自动恢复。
5. 收到的消息显示在该页；图片消息的 `data` Base64 字段只显示字符数，不显示原文。

系统命令 Topic `hikvision/<deviceKey>/command/v1` 由网关强制管理，不能通过自选订阅取消。当前 Broker 不支持 `+`、`#`，自选 Topic 的 UTF-8 编码也不能超过255字节。

## 5. 安装和运行

如需重建环境，以下命令会在本目录创建 `.venv` 并安装依赖，会写文件并访问网络：

```powershell
Set-Location gateway
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item config/settings.example.json config/settings.json
.\.venv\Scripts\python.exe main.py
```

必须使用64位Python，因为当前适配目标是 HCNetSDK Win64。默认 SDK 目录为仓库根目录的 `vendor/hikvision-sdk/`，证书目录为 `backend/local-certs/`；二者都不会进入 Git。首次启动依次填写设备密码、MQTT账号密码，检查路径，然后点击“启动网关”。

## 6. 主动抓拍与门禁状态

界面“本地主动抓拍”按钮在后台线程调用 `NET_DVR_CaptureJPEGPicture_NEW`。不勾选“本地抓拍后发布 MQTT”时，图片只用于界面预览；勾选后，图片消息和结果分别进入：

```text
hikvision/<deviceKey>/camera/capture/v1
hikvision/<deviceKey>/camera/capture/result/v1
```

抓拍使用设备登录结果中的起始视频通道，未返回时回退到1号通道。缓冲区从512 KiB逐步扩到8 MiB；错误码43表示图片超过当前缓冲区，错误码23表示设备/固件不支持该接口。

“刷新门禁状态”只读查询1号门，并把锁状态、门模式、门磁、防拆和供电状态发布到：

```text
hikvision/<deviceKey>/access/status/v1
```

## 7. 人员、卡片与人脸管理

人员管理页只有在网关成功登录设备后才可操作。实际调用关系是：

```text
Tkinter人员管理页
→ GatewayController后台操作线程
→ PersonnelService校验工号、时间和删除范围
→ IsapiJsonTransport组织UTF-8 JSON或人脸二进制
→ HCNetSDK透传ISAPI
→ DS-K1T671M人员资料库
→ 结果通过Queue回到Tkinter主线程
```

第一版包含：

1. 分页读取设备人员列表。
2. 新增和修改工号、姓名、启用状态、有效期及一个门权限。
3. 给已经存在的人员添加、查询和删除普通卡片。
4. 选择本地图片并上传或替换人脸；图片会去除EXIF，转为最长边不超过1920像素、最大200 KiB的JPEG后直接传给设备。
5. 删除当前选中的单个人员；界面会再次说明该操作不可恢复，且设备可能连带删除此人的卡片和人脸。

人员、卡片和人脸操作在后台串行执行，不阻塞Tkinter主线程，也不会让两个资料写入流程在设备端交叉。设备已经存在同工号、照片质量不合格或固件不支持某字段时，即使SDK网络调用成功，网关仍会解析设备的 `statusCode` 并把业务失败显示出来。

## 8. 实时预览

实时预览页默认使用1号通道和子码流。子码流带宽较低，更适合门禁控制台长时间显示；需要更高清画面时可以改为主码流。

```text
Tkinter主线程取得视频区域HWND
→ 后台线程调用NET_DVR_RealPlay_V40
→ HCNetSDK和PlayCtrl直接取流、解码、绘制
→ 点击停止或关闭网关
→ NET_DVR_StopRealPlay
→ 注销设备
→ NET_DVR_Cleanup
```

视频不转换为Base64、不发布MQTT、不写MySQL，也不自动录像。网关停止时会先停止预览，再注销设备并释放SDK，避免留下失效的播放句柄。若设备没有1号视频通道，可在界面填写设备实际返回的通道号；错误码仍会显示在运行日志和错误窗口中。

## 9. 远程命令示例

先在网关界面输入同一条远程命令密钥，并勾选“允许 MQTT 远程瞬时开门”。签名工具只生成JSON，不连接Broker、不控制设备：

```powershell
.\.venv\Scripts\python.exe tools\sign_command.py <界面显示的deviceKey>
```

主动抓拍命令需要勾选“允许 MQTT 远程主动抓拍”，并运行：

```powershell
.\.venv\Scripts\python.exe tools\sign_command.py <deviceKey> --type camera.capture
```

把输出在30秒内以QoS 0、Retain=false发布到：

```text
hikvision/<deviceKey>/command/v1
```

命令必须通过 HMAC、目标设备、UUID、时间窗、nonce 和SQLite重放检查。开门与抓拍有独立开关；抓拍另有5秒限流。通用执行结果发布到 `command/result/v1`，抓拍图片和抓拍专用结果发布到 `camera/capture/v1` 与 `camera/capture/result/v1`。

## 10. 无设备测试

下面的命令不连接设备和Broker。使用 `-B` 避免生成 `__pycache__`；SQLite测试使用内存数据库：

```powershell
python -B -m unittest discover -s tests -v
```

真实联调必须分阶段授权：SDK加载与登录、门禁布防、MQTT写库、最后才是现场确认后的一次物理开门。

## 11. 常见错误

- 把设备 SDK 登录端口当成 HTTP 端口：两者可能使用不同端口，请以设备配置为准。
- 用1883发布：当前Broker会关闭连接，必须使用8883和mTLS证书。
- 忽略256 KiB报文上限：当前图片会压缩到96 KiB JPEG并预留MQTT头空间；其他大Payload仍可能被Netty拒绝。
- 在SDK回调结束后继续使用图片指针：该内存可能已经失效，本项目会在回调内立即复制。
- 从后台线程直接修改Tkinter控件：会随机报错或卡死，本项目统一通过Queue和`after()`更新。
- 把Paho的QoS 0发送成功当成数据库成功：它只能证明数据已交给网络层，不能证明Broker的MySQL事务已提交。
- 新增人员后立即上传人脸却没有先确认人员创建成功：人脸必须关联已经存在的工号。
- 把SDK函数返回成功当成人员业务成功：还必须检查设备JSON中的`statusCode`和`statusString`。
- 关闭窗口前没有停止实时预览：本项目会按“停止预览→注销→清理SDK”自动处理，不要在外部强制终止进程。
