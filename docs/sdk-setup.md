# HCNetSDK 放置说明

海康 HCNetSDK 属于厂商组件，本仓库不提供 DLL、库文件、头文件、示例程序或 CHM 文档。请从海康威视官方渠道取得与你的设备、操作系统位数和许可范围匹配的版本。

## 推荐目录

将运行网关所需的文件放到仓库根目录下的 `vendor/hikvision-sdk/`。`vendor/` 已被 Git 忽略。

```text
vendor/hikvision-sdk/
├── HCNetSDK.dll
├── HCCore.dll
├── PlayCtrl.dll
├── libcrypto-3-x64.dll
├── libssl-3-x64.dll
└── HCNetSDKCom/
```

网关启动时会检查以上项目。不同 SDK 发行包可能需要额外依赖 DLL，请保留厂商包内相应目录结构。

也可以在网关界面中选择工作区之外的现有 SDK 目录。路径只写入本机 `gateway/config/settings.json`，该文件不会进入 Git。

## 证书

网关默认从 `backend/local-certs/` 读取：

```text
ca.crt.pem
client-a.crt.pem
client-a.key.pem
```

证书和私钥必须由使用者在本机生成或安全分发。任何私钥都不应提交到仓库、Issue、日志或截图中。
