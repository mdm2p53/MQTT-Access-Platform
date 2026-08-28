# Hikvision MQTT Access Platform

此项目为本人大二暑期实习学习项目

一套面向海康 DS-K1T671M 门禁设备的端到端 MQTT 学习与集成项目。Windows 边缘网关通过 HCNetSDK 接收设备事件、管理人员资料并显示实时视频，再使用 MQTT 3.1.1/mTLS 把标准化消息发送到 Java Broker；Broker 负责认证、订阅路由和 MySQL 持久化。

> 本项目用于学习、实验和受控环境集成。涉及门禁开门、人员删除等物理设备操作时，请在现场授权和明确回滚方案下执行。

## 架构

```mermaid
flowchart LR
    Device[DS-K1T671M 门禁设备]
    Gateway[Python / Tkinter 边缘网关]
    Broker[Spring Boot / Netty MQTT Broker]
    DB[(MySQL)]
    Operator[本地操作员]

    Device -->|HCNetSDK 事件、预览、ISAPI| Gateway
    Operator -->|本地 GUI| Gateway
    Gateway -->|MQTT 3.1.1 + mTLS :8883| Broker
    Broker -->|JPA + Flyway| DB
```

## 核心能力

- Netty 实现的 MQTT 3.1.1 Broker，区分 1883 只读接入与 8883 mTLS 完整接入。
- MySQL 用户认证、订阅关系、消息和客户端状态持久化，Flyway 管理表结构。
- HCNetSDK 登录、报警布防、门禁事件解析、主动抓拍和原生实时预览。
- 人员、卡片和人脸资料管理，危险删除操作限制为明确的单个人员。
- SQLite Outbox 处理网关短暂断网，图片压缩、Base64 编码和分片控制报文大小。
- HMAC、时间窗、nonce 和重放检查保护远程瞬时开门与主动抓拍命令。
- 不连接设备和 Broker 即可运行的 Python 单元测试。

## 仓库结构

```text
.
├── backend/                 Spring Boot / Netty MQTT Broker
│   ├── src/
│   ├── config/              本机秘密配置示例
│   └── docs/                Broker 架构与调用关系
├── gateway/                 Windows / Tkinter 海康边缘网关
│   ├── gateway/             应用源码
│   ├── tests/               无设备单元测试
│   ├── tools/               命令签名等辅助工具
│   └── config/              非敏感配置示例
├── docs/                    SDK 放置与公开发布说明
├── THIRD_PARTY_NOTICES.md
└── LICENSE
```

海康 SDK、TLS 私钥、设备密码、MQTT 密码、数据库密码、运行数据库和虚拟环境均不进入版本库。

## 环境要求

- JDK 17、Spring Boot 4.1.0
- MySQL 8.x
- 64 位 Windows（网关与当前 HCNetSDK）
- 64 位 Python 3.10 或更高版本
- 海康 HCNetSDK Win64，由使用者根据厂商授权自行获取

## 快速开始

### 1. 准备 Broker 数据库和配置

创建 MySQL 数据库，字符集建议使用 `utf8mb4`：

```sql
CREATE DATABASE mqtt_broker_learning
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
```

复制秘密配置模板并填写本机值：

```powershell
Set-Location backend
Copy-Item config/secrets.properties.example config/secrets.properties
```

将你自己生成的证书放在 `backend/local-certs/`：

```text
server.crt.pem
server.key.pem
ca.crt.pem
client-a.crt.pem
client-a.key.pem
```

启动 Broker：

```powershell
.\mvnw.cmd spring-boot:run
```

默认端口为预留 HTTP `8081`、MQTT TCP `1883` 和 MQTT mTLS `8883`；当前版本尚未提供 HTTP Controller。

### 2. 准备并启动网关

先按 [SDK 放置说明](docs/sdk-setup.md) 准备厂商文件，再创建 Python 环境：

```powershell
Set-Location ..\gateway
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item config/settings.example.json config/settings.json
.\.venv\Scripts\python.exe main.py
```

首次启动时，在界面中确认设备地址、SDK 路径和证书路径，并输入设备密码、MQTT 密码、私钥密码及可选的远程命令密钥。这些敏感值只保存在进程内存中。

## 测试

```powershell
Set-Location backend
.\mvnw.cmd "-Dtest=BrokerPropertiesTest" test

Set-Location ..\gateway
python -B -m unittest discover -s tests -v
```

后端全量 `mvnw test` 会启动 Spring 上下文、连接 MySQL 并绑定 MQTT 端口，需要准备数据库、TLS 材料和空闲端口。上面的命令只运行不依赖外部服务的配置单元测试。

完整硬件联调建议依次验证 SDK 加载与登录、事件布防、MQTT 写库、主动抓拍，最后再在现场授权下验证一次瞬时开门。

## 安全说明

- 请勿提交 `backend/local-certs/`、`backend/config/secrets.properties` 或 `gateway/config/settings.json`。
- 示例中的 `192.0.2.10` 属于文档示例地址，请替换为受控网络内的真实设备地址。
- 1883 接入只允许已有用户订阅；网关发布使用 8883 和 mTLS。
- 每次启动默认关闭 MQTT 远程开门和远程抓拍，需要操作员显式启用。
- Broker 当前会记录完整 Payload，图片消息可能进入日志与数据库，只适合受控环境。

更详细的 Broker 调用关系见 [backend/docs/architecture-notes.md](backend/docs/architecture-notes.md)，网关接口、Topic 与安全边界见 [gateway/README.md](gateway/README.md)。

## 许可与第三方组件

仓库当前保留全部权利。海康 HCNetSDK 不随仓库分发，其使用受海康威视提供的许可条款约束。详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
