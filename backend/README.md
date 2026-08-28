# Java MQTT Broker

此模块使用 Spring Boot、Netty、MySQL、JPA 和 Flyway 实现 MQTT 3.1.1 Broker。

## 端口和访问模式

| 端口 | 协议 | 访问模式 |
| --- | --- | --- |
| 8081 | HTTP | 预留端口，当前尚无 HTTP Controller |
| 1883 | MQTT TCP | 已有数据库用户可登录、订阅，禁止发布 |
| 8883 | MQTT over TLS | mTLS，允许订阅和发布 |

## 本地配置

```powershell
Copy-Item config/secrets.properties.example config/secrets.properties
```

然后填写数据库账号、数据库密码和可选的服务器私钥密码。TLS 证书默认从 `local-certs/` 加载；该目录已被根级 `.gitignore` 排除。

## 运行与测试

```powershell
.\mvnw.cmd spring-boot:run
.\mvnw.cmd "-Dtest=BrokerPropertiesTest" test
```

全量 `mvnw test` 包含 Spring 上下文测试，会连接 MySQL、加载 TLS 材料并绑定 MQTT 端口。运行前请先完成本地配置并停止占用 1883/8883 的进程。

数据库结构由 `src/main/resources/db/migration/` 中的 Flyway 脚本管理。代码结构和完整调用链见 [docs/architecture-notes.md](docs/architecture-notes.md)。
