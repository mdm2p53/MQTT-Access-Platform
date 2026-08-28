# Java MQTT Broker 架构与调用关系

## 1.当前项目整体结构

    LearningApplication
            ↓
    Spring Boot启动并创建各层Bean
            ↓
    ├── Spring MVC HTTP管理入口：8081
    ├── Netty MQTT普通TCP入口：1883
    ├── Netty MQTT TLS入口：8883
    ├── application业务层
    ├── domain数据对象
    ├── MySQL持久化层
    └── 旧Socket教学代码

    当前主要端口：

    8081
        → Spring MVC HTTP接口

    1883
        → Netty普通MQTT
        → READ_ONLY
        → 必须使用数据库中的已有用户登录
        → 允许订阅
        → 不允许发布

    8883
        → Netty MQTT over TLS
        → 当前要求客户端证书，也就是mTLS
        → FULL_ACCESS
        → 用户不存在时允许自动注册
        → 允许订阅和发布

    注意：
    READ_ONLY和FULL_ACCESS是项目自己的业务权限，
    不是MQTT或TLS协议自带的权限。

## 2.启动、配置和Spring生命周期

- LearningApplication

    项目启动类。

    执行：

    main()
            ↓
    SpringApplication.run()
            ↓
    创建Spring容器
            ↓
    扫描@Component、@Service、@RestController、@Configuration
            ↓
    创建并注入项目中的Bean
            ↓
    调用@PostConstruct方法

- BrokerProperties

    普通MQTT端口配置类。

    使用：

    @ConfigurationProperties(prefix = "broker.mqtt")
            ↓
    读取broker.mqtt.port
            ↓
    保存到port字段

    NettyMqttServer调用getPort()取得普通MQTT监听端口。

- BrokerTlsProperties

    TLS配置类。

    保存：

    enabled
        → 是否开启TLS入口

    port
        → TLS监听端口

    certificatePath
        → Broker服务器证书路径

    privateKeyPath
        → Broker服务器私钥路径

    privateKeyPassword
        → 服务器私钥密码

    clientCertificateRequired
        → 是否强制客户端提供证书

    trustedClientCaCertificatePath
        → 用来验证客户端证书的CA证书路径

    这个类只保存配置，
    不创建SslContext，也不监听端口。

- NettyTlsConfiguration

    TLS业务配置类，负责创建SslContext Bean。

    调用关系：

    Spring
            ↓
    mqttServerSslContext(BrokerTlsProperties)
            ↓
    requireRegularFile()检查服务器证书和私钥
            ↓
    检查私钥密码
            ↓
    SslContextBuilder.forServer()
            ↓
    配置TLSv1.3和TLSv1.2
            ↓
    判断是否要求客户端证书
            ↓
    build()
            ↓
    返回SslContext
            ↓
    注入NettyTlsMqttServer

    开启客户端证书时：

    trustedClientCaCertificatePath
            ↓
    trustManager()
            ↓
    ClientAuth.REQUIRE
            ↓
    Broker必须验证客户端证书

    没有开启客户端证书时使用ClientAuth.NONE。

- PasswordConfiguration

    密码处理配置类。

    创建：

    BCryptPasswordEncoder
            ↓
    以PasswordEncoder接口类型注册为Spring Bean

    声明类型：

    PasswordEncoder

    运行时实际对象：

    BCryptPasswordEncoder

    后续由MqttUserAuthenticationService和
    MqttUserManagementService共同使用。

- MqttExecutorConfiguration

    创建执行MQTT数据库工作的后台线程池。

    当前由以下Handler共同使用：

    MqttConnectHandler
        → 用户认证和自动注册

    MqttSubscribeHandler
        → 保存订阅

    MqttUnsubscribeHandler
        → 删除订阅

    MqttPublishHandler
        → 保存消息历史

    Bean名称：

    mqttAuthenticationExecutor

    Bean名称仍保留早期的authentication命名，
    但现在用途已经扩展为通用MQTT数据库执行器。

    声明类型：

    Executor

    运行时实际对象：

    ThreadPoolTaskExecutor

    默认配置：

    核心线程数 = 4
    最大线程数 = 8
    等待队列容量 = 100
    线程名称前缀 = mqtt-auth-

    队列和线程都满时：

    AbortPolicy
            ↓
    execute()抛出RejectedExecutionException
            ↓
    对应Handler返回失败响应或关闭连接

    不能使用CallerRunsPolicy，
    因为它可能让Netty EventLoop自己执行MySQL或BCrypt，
    从而阻塞网络线程。

- BrokerLifecycleObserver

    用来观察Spring Bean生命周期。

    Spring创建Bean完成
            ↓
    @PostConstruct onInitialized()

    Spring容器准备关闭
            ↓
    @PreDestroy onDestroy()

    这个类只输出生命周期信息，
    不负责启动Netty服务器。

## 3.接入层 web

    web层主要负责接收HTTP请求，
    创建参数或数据对象，
    再调用application业务层。

    web层不直接操作Netty Channel，
    也不直接访问MySQL。

- BrokerStatusController

    处理：

    GET /api/broker/status

    调用关系：

    Spring MVC
            ↓
    BrokerStatusController.getStatus()
            ↓
    BrokerStatusService.getStatus()
            ↓
    返回BrokerStatus
            ↓
    Spring MVC转换成JSON

- BrokerConfigController

    处理：

    GET /api/broker/config/mqtt-port

    调用关系：

    BrokerConfigController
            ↓
    BrokerProperties.getPort()
            ↓
    返回普通MQTT端口

    当前返回的是broker.mqtt.port，
    不是TLS端口。

- SubscriptionController

    处理测试订阅：

    POST /api/broker/subscriptions/subscribe

    参数来源：

    clientId
    topicFilter

    执行：

    接收clientId和topicFilter
            ↓
    new Subscription(clientId, topicFilter)
            ↓
    SubscriptionRegistry.add()
            ↓
    返回Subscription

    这个HTTP入口主要用于测试业务层。
    真正MQTT客户端的订阅由MqttSubscribeHandler处理。

- BrokerMessageController

    处理测试发布：

    POST /api/broker/messages/publish

    参数来源：

    topic
    payload

    执行：

    接收topic和payload
            ↓
    new BrokerMessage(topic, payload)
            ↓
    MessageRouter.route(message)
            ↓
    返回BrokerMessage

    这个HTTP入口可以直接测试订阅匹配和消息路由。
    真正MQTT客户端的发布由MqttPublishHandler处理。

## 4.业务层 application

- BrokerStatusService

    负责生成Broker状态。

    直接依赖：

    ConnectionRegistry

    调用：

    getStatus()
            ↓
    ConnectionRegistry.count()
            ↓
    new BrokerStatus("RUNNING", 在线连接数)
            ↓
    返回BrokerStatus

    当前RUNNING是固定字符串，
    不是对1883、8883和数据库健康状态的完整检测。

- ConnectionRegistry

    保存当前在线客户端和真实网络连接。

    内部使用：

    ConcurrentHashMap<String, ClientConnection>

    key
        → clientId

    value
        → ClientConnection实现对象

    主要方法：

    register(connection)
        → 使用connection.clientId()作为key保存连接

    find(clientId)
        → 根据clientId查询连接

    remove(clientId)
        → 客户端断开后删除连接

    count()
        → 返回当前在线连接数量

    可能保存的运行时对象：

    ClientConnection声明类型
            ↓
    ├── NettyClientConnection实际对象
    └── SocketClientConnection实际对象

    当前重复clientId会覆盖Map中的旧值，
    但还没有完整关闭旧连接的重复登录处理。

- SubscriptionRegistry

    管理当前内存中的订阅关系。

    内部使用：

    CopyOnWriteArrayList<Subscription>

    主要方法：

    add(subscription)
        → addIfAbsent()
        → 避免完全相同的Subscription重复保存

    remove(clientId, topicFilter)
        → removeIf()
        → 删除指定客户端的指定订阅
        → 返回是否删除了内存记录

    findMatching(topic)
        → 遍历所有Subscription
        → topic.equals(topicFilter)
        → 返回匹配结果的只读List

    当前只支持精确Topic匹配，
    还不支持+和#通配符。

    SubscriptionRegistry只负责运行时内存订阅。

    MySQL订阅的保存、加载和删除由
    MqttSubscriptionService负责。

- MessageRouter

    负责把一条BrokerMessage发送给所有匹配且在线的客户端。

    直接依赖：

    SubscriptionRegistry
    ConnectionRegistry

    调用关系：

    route(BrokerMessage message)
            ↓
    message.topic()取得发布Topic
            ↓
    SubscriptionRegistry.findMatching(topic)
            ↓
    得到List<Subscription>
            ↓
    遍历每一条Subscription
            ↓
    subscription.clientId()
            ↓
    ConnectionRegistry.find(clientId)
            ↓
    得到ClientConnection
            ↓
    connection.send(message)

    如果没有订阅者：

    matches.isEmpty()
            ↓
    不发送消息

    如果订阅者不在线：

    ConnectionRegistry.find()返回null
            ↓
    不调用send()

    MessageRouter只依赖ClientConnection接口，
    不直接依赖Socket或Netty Channel。

- MqttUserAuthenticationResult

    MQTT用户认证结果枚举。

    可选值：

    SUCCESS
        → 认证成功

    USER_NOT_FOUND
        → 数据库中没有该用户

    BAD_CREDENTIALS
        → 用户名或密码不合法、密码不匹配

    DISABLED
        → 用户存在但已被禁用

    数据流：

    MqttUserAuthenticationService产生结果
            ↓
    MqttConnectHandler接收结果
            ↓
    转换成MQTT CONNACK返回码

- MqttUserAuthenticationService

    负责认证数据库中的已有用户。

    它是Spring Service。

    直接依赖：

    MqttUserRepository
    PasswordEncoder

    调用：

    authenticate(username, rawPassword)
            ↓
    去掉username两端空格
            ↓
    检查用户名和密码是否为空、用户名是否过长
            ↓
    MqttUserRepository.findByUsername(username)
            ↓
    返回Optional<MqttUserEntity>

    用户不存在：

    Optional.empty()
            ↓
    返回USER_NOT_FOUND

    用户存在：

    Optional.get()
            ↓
    得到MqttUserEntity
            ↓
    PasswordEncoder.matches(明文密码, passwordHash)
            ↓
    检查enabled
            ↓
    返回SUCCESS、BAD_CREDENTIALS或DISABLED

    这个类不创建用户，
    也不直接处理MQTT CONNECT。

- MqttUserManagementService

    当前负责创建新的MQTT用户。

    它是Spring Service。

    直接依赖：

    MqttUserRepository
    PasswordEncoder

    调用：

    createUser(username, rawPassword)
            ↓
    整理并校验参数
            ↓
    MqttUserRepository.findByUsername()
            ↓
    检查用户名是否已经存在
            ↓
    PasswordEncoder.encode(rawPassword)
            ↓
    得到BCrypt密码哈希
            ↓
    new MqttUserEntity(username, passwordHash, true)
            ↓
    MqttUserRepository.save(user)
            ↓
    Hibernate生成INSERT
            ↓
    MySQL保存用户并生成id
            ↓
    返回Long类型的用户id

    明文密码只用于当前认证或注册过程，
    数据库中只能保存passwordHash。

- MqttSubscriptionService

    负责MQTT订阅的业务规则和持久化协调。

    它是Spring Service。

    直接依赖：

    MqttSubscriptionRepository
    SubscriptionRegistry

    saveSubscription(clientId, topicFilter, qos)：

    校验clientId、Topic Filter和QoS
            ↓
    MqttSubscriptionRepository
        .findByClientIdAndTopicFilter()
            ↓
    数据库中不存在时创建MqttSubscriptionEntity
            ↓
    MqttSubscriptionRepository.save()
            ↓
    MySQL保存订阅
            ↓
    new Subscription(clientId, topicFilter)
            ↓
    SubscriptionRegistry.add()
            ↓
    返回Subscription

    loadSubscriptions(clientId)：

    MqttSubscriptionRepository.findByClientId()
            ↓
    得到List<MqttSubscriptionEntity>
            ↓
    每个Entity转换成Subscription
            ↓
    重新加入SubscriptionRegistry
            ↓
    返回只读List<Subscription>

    当前已经提供loadSubscriptions()，
    但MqttConnectHandler还没有在客户端重连时调用它。

    removeSubscription(clientId, topicFilter)：

    @Transactional事务开始
            ↓
    Repository删除MySQL记录
            ↓
    SubscriptionRegistry删除内存记录
            ↓
    任意一边删除成功就返回true

    当前只允许QoS 0订阅。

- MqttMessagePersistenceService

    负责保存Broker收到的MQTT PUBLISH消息。

    它是Spring Service。

    直接依赖：

    MqttMessageRepository

    saveMessage(
        publisherClientId,
        publisherUsername,
        topic,
        payload,
        qos,
        retainFlag,
        duplicateFlag,
        packetId
    )：

    @Transactional事务开始
            ↓
    validateMessage()检查参数
            ↓
    new MqttMessageEntity(...)
            ↓
    MqttMessageRepository.save()
            ↓
    Hibernate生成INSERT
            ↓
    MySQL写入mqtt_message
            ↓
    返回MySQL生成的消息id

    数据库保存原始byte[] Payload，
    不会先把消息强制转换成文本。

    当前只接受QoS 0，
    因此packetId必须为null。

## 5.数据对象 domain

- BrokerMessage

    Java record。

    保存：

    topic
        → 消息主题

    payload
        → 当前项目中的UTF-8文本消息

    创建位置：

    BrokerMessageController
    SocketCommandHandler
    MqttPublishHandler

    使用位置：

    MessageRouter
    ClientConnection.send()

    MQTT Payload本质上可以是任意二进制数据，
    当前使用String是学习阶段的限制。

- BrokerStatus

    Java record。

    保存：

    status
        → 当前固定为RUNNING

    clientCount
        → ConnectionRegistry中的在线连接数

    创建者：

    BrokerStatusService

    后续使用者：

    BrokerStatusController
            ↓
    Spring MVC转换成JSON

- Subscription

    Java record。

    保存一条订阅关系：

    clientId
        → 谁订阅

    topicFilter
        → 订阅哪个Topic Filter

    创建位置：

    SubscriptionController
    SocketCommandHandler
    MqttSubscriptionService

    保存位置：

    SubscriptionRegistry
    mqtt_subscription表

## 6.网络抽象 transport

- ClientConnection

    网络连接接口，规定所有客户端连接都必须拥有：

    clientId()
        → 返回连接属于哪个客户端

    send(BrokerMessage)
        → 向客户端发送Broker消息

    close()
        → 关闭连接

    实现关系：

    ClientConnection
            ↓
    ├── SocketClientConnection
    └── NettyClientConnection

    MessageRouter使用ClientConnection声明类型。

    当实际对象是NettyClientConnection时：

    connection.send(message)
            ↓
    调用NettyClientConnection.send()

    当实际对象是SocketClientConnection时：

    connection.send(message)
            ↓
    调用SocketClientConnection.send()

    这样业务路由不需要知道底层使用Socket还是Netty。

## 7.Netty MQTT网络入口

- NettyMqttServer

    普通MQTT TCP服务器。

    它是Spring Bean。

    直接依赖：

    BrokerProperties
    MqttConnectHandler
    MqttSubscribeHandler
    MqttUnsubscribeHandler
    MqttPublishHandler
    MqttControlPacketHandler

    Spring创建完成：

    @PostConstruct start()
            ↓
    创建bossGroup
            ↓
    创建workerGroup
            ↓
    创建ServerBootstrap
            ↓
    配置NioServerSocketChannel
            ↓
    配置ChannelInitializer
            ↓
    bind(brokerProperties.getPort())
            ↓
    监听1883

    bossGroup
        → 接收新TCP连接

    workerGroup
        → 处理连接上的网络读写事件

    每条普通连接建立时：

    Netty创建SocketChannel
            ↓
    initChannel(socketChannel)
            ↓
    ACCESS_MODE = READ_ONLY
            ↓
    安装Pipeline

    普通连接Pipeline：

    MqttDecoder
            ↓
    MqttEncoder
            ↓
    MqttConnectHandler
            ↓
    MqttSubscribeHandler
            ↓
    MqttUnsubscribeHandler
            ↓
    MqttPublishHandler
            ↓
    MqttControlPacketHandler

    Spring关闭前：

    @PreDestroy stop()
            ↓
    关闭serverChannel
            ↓
    关闭workerGroup
            ↓
    关闭bossGroup

- NettyTlsMqttServer

    MQTT over TLS服务器。

    只有broker.mqtt.tls.enabled=true时，
    Spring才创建这个Bean。

    直接依赖：

    BrokerTlsProperties
    SslContext
    五个MQTT Handler

    启动流程与NettyMqttServer相似，
    但监听的是TLS端口8883。

    每条TLS连接建立时：

    Netty创建SocketChannel
            ↓
    ACCESS_MODE = FULL_ACCESS
            ↓
    sslContext.newHandler()
            ↓
    为当前Channel创建SslHandler
            ↓
    安装TLS Pipeline

    TLS入站Pipeline：

    客户端加密TCP字节
            ↓
    SslHandler执行TLS握手、证书验证和解密
            ↓
    MqttDecoder解析MQTT报文
            ↓
    MQTT业务Handler

    TLS出站流程：

    MQTT消息对象
            ↓
    MqttEncoder编码
            ↓
    SslHandler加密
            ↓
    TCP发送

    SslHandler必须放在MqttDecoder前面，
    否则MqttDecoder会把TLS密文当成MQTT报文。

    当前clientCertificateRequired=true，
    因此客户端必须先通过mTLS客户端证书校验，
    才能继续发送MQTT CONNECT。

- MqttChannelAttributes

    定义保存在每条Netty Channel上的状态标签。

    这个类只定义AttributeKey，
    不负责给属性赋值。

    CLIENT_ID
        → CONNECT中的clientId

    USERNAME
        → 数据库认证成功后的username

    ACCESS_MODE
        → READ_ONLY或FULL_ACCESS

    AUTHENTICATED
        → 是否完成数据库用户名密码认证

    CONNECT_RECEIVED
        → 当前连接是否已经发送过CONNECT

    每条Channel都有自己的属性值，
    不同客户端之间不会共用。

- MqttConnectionAccessMode

    连接访问模式枚举。

    READ_ONLY
        → 普通1883连接
        → 只能使用已有数据库用户
        → 当前不允许PUBLISH

    FULL_ACCESS
        → TLS 8883连接
        → 用户不存在时允许自动注册
        → 当前允许PUBLISH

## 8.MQTT Handler调用关系

- MqttConnectHandler

    负责处理MQTT CONNECT。

    它是Spring Bean，
    同一个Handler对象可以被多条Channel的Pipeline共享。

    直接依赖：

    ConnectionRegistry
    MqttUserAuthenticationService
    MqttUserManagementService
    Executor authenticationExecutor

    CONNECT入口：

    MqttDecoder
            ↓
    生成MqttConnectMessage
            ↓
    MqttConnectHandler.channelRead0(context, connectMessage)

    第一步，检查连接状态：

    读取CONNECT_RECEIVED
            ↓
    如果已经是true
            ↓
    说明同一连接重复发送CONNECT
            ↓
    关闭连接

    第一次CONNECT：

    CONNECT_RECEIVED = true
            ↓
    读取clientId
            ↓
    extractUsername()
            ↓
    extractPassword()
            ↓
    读取ACCESS_MODE

    clientId为空：

    sendRejectedConnAckAndClose()
            ↓
    返回IDENTIFIER_REJECTED
            ↓
    关闭Channel

    参数初步合法：

    authenticationExecutor.execute(
        authenticateInBackground任务
    )
            ↓
    任务离开Netty EventLoop
            ↓
    交给mqtt-auth线程执行

    后台认证：

    authenticateInBackground()
            ↓
    authenticateOrRegister(username, rawPassword, accessMode)
            ↓
    MqttUserAuthenticationService.authenticate()

    已有用户：

    数据库认证结果不是USER_NOT_FOUND
            ↓
    直接返回SUCCESS、BAD_CREDENTIALS或DISABLED

    用户不存在并且是READ_ONLY：

    返回USER_NOT_FOUND
            ↓
    不允许自动注册

    用户不存在并且是FULL_ACCESS：

    MqttUserManagementService.createUser()
            ↓
    BCrypt计算密码哈希
            ↓
    MySQL保存新用户
            ↓
    返回SUCCESS

    如果两个客户端同时注册同一用户名：

    其中一个可能遇到参数或数据库唯一约束异常
            ↓
    再调用authenticationService.authenticate()
            ↓
    密码相同则成功
            ↓
    密码不同则失败

    数据库处理结束：

    context.channel().eventLoop().execute()
            ↓
    切回当前Channel的Netty EventLoop
            ↓
    completeAuthentication()

    认证失败：

    MqttUserAuthenticationResult
            ↓
    转换为CONNACK返回码
            ↓
    sendRejectedConnAckAndClose()

    认证成功：

    CLIENT_ID = clientId
            ↓
    USERNAME = username
            ↓
    AUTHENTICATED = true
            ↓
    new NettyClientConnection(clientId, channel)
            ↓
    ConnectionRegistry.register(connection)
            ↓
    sendAcceptedConnAck()

    Channel断开：

    channelInactive()
            ↓
    从Channel读取CLIENT_ID
            ↓
    ConnectionRegistry.remove(clientId)
            ↓
    继续传播channelInactive事件

- MqttSubscribeHandler

    负责处理MQTT SUBSCRIBE并返回SUBACK。

    直接依赖：

    MqttSubscriptionService
    Executor databaseExecutor

    调用：

    MqttDecoder生成MqttSubscribeMessage
            ↓
    MqttSubscribeHandler.channelRead0()
            ↓
    检查AUTHENTICATED == true
            ↓
    读取CLIENT_ID
            ↓
    读取packetId
            ↓
    遍历topicSubscriptions
            ↓
    把Topic Filter复制成普通Java List
            ↓
    databaseExecutor.execute()
            ↓
    切换到mqtt-auth后台线程
            ↓
    saveSubscriptionsInBackground()
            ↓
    逐个调用MqttSubscriptionService
        .saveSubscription(clientId, topicFilter, 0)
            ↓
    同时保存到MySQL和SubscriptionRegistry
            ↓
    为每个Topic记录QoS 0或FAILURE结果
            ↓
    channel.eventLoop().execute()
            ↓
    切回Netty EventLoop
            ↓
    sendSubAck()
            ↓
    使用原packetId返回SUBACK

    未认证连接发送SUBSCRIBE：

    关闭Channel

    如果某个Topic保存失败：

    其他Topic继续处理
            ↓
    SUBACK中对应位置返回FAILURE

    如果线程池拒绝任务：

    不阻塞EventLoop
            ↓
    为全部Topic返回FAILURE

- MqttUnsubscribeHandler

    负责处理MQTT UNSUBSCRIBE并返回UNSUBACK。

    直接依赖：

    MqttSubscriptionService
    Executor databaseExecutor

    调用：

    MqttDecoder生成MqttUnsubscribeMessage
            ↓
    MqttUnsubscribeHandler.channelRead0()
            ↓
    检查AUTHENTICATED
            ↓
    读取CLIENT_ID和packetId
            ↓
    把Topic Filter复制成普通Java List
            ↓
    databaseExecutor.execute()
            ↓
    removeSubscriptionsInBackground()
            ↓
    逐个调用MqttSubscriptionService
        .removeSubscription(clientId, topicFilter)
            ↓
    删除mqtt_subscription数据库记录
            ↓
    删除SubscriptionRegistry内存记录
            ↓
    channel.eventLoop().execute()
            ↓
    使用原packetId发送UNSUBACK

    删除不存在的订阅：

    不属于协议错误
            ↓
    仍然返回正常UNSUBACK

    数据库异常或线程池拒绝任务：

    MQTT 3.1.1的UNSUBACK没有失败原因码
            ↓
    不发送虚假的成功响应
            ↓
    关闭Channel

- MqttPublishHandler

    负责处理MQTT PUBLISH，
    先持久化消息，成功后再路由。

    直接依赖：

    MessageRouter
    MqttMessagePersistenceService
    Executor databaseExecutor

    调用：

    MqttDecoder生成MqttPublishMessage
            ↓
    MqttPublishHandler.channelRead0()
            ↓
    检查AUTHENTICATED == true
            ↓
    读取CLIENT_ID
            ↓
    读取USERNAME
            ↓
    读取ACCESS_MODE

    READ_ONLY或缺少FULL_ACCESS：

    关闭Channel
            ↓
    不执行路由

    FULL_ACCESS：

    读取topic、QoS、Retain和DUP
            ↓
    当前只接受QoS 0
            ↓
    把ByteBuf Payload复制成byte[]
            ↓
    databaseExecutor.execute()
            ↓
    saveAndRouteInBackground()
            ↓
    MqttMessagePersistenceService.saveMessage()
            ↓
    原始Payload写入mqtt_message
            ↓
    数据库提交成功
            ↓
    context.executor().execute()
            ↓
    切回当前Channel的EventLoop
            ↓
    routeSavedMessage()
            ↓
    byte[]暂时按UTF-8转换成String
            ↓
    new BrokerMessage(topic, payload)
            ↓
    MessageRouter.route()

    为什么必须复制Payload：

    channelRead0()结束
            ↓
    SimpleChannelInboundHandler会释放MqttPublishMessage
            ↓
    后台线程不能继续持有其中的ByteBuf
            ↓
    所以进入后台线程前复制成普通byte[]

    如果数据库保存失败：

    不进行消息路由
            ↓
    切回EventLoop关闭连接

    当前设计保证：

    MySQL保存成功
            ↓
    才把消息发送给订阅者

- MqttControlPacketHandler

    当前负责处理剩余MQTT控制报文。

    进入处理前：

    检查AUTHENTICATED
            ↓
    读取CLIENT_ID

    PINGREQ：

    收到PINGREQ
            ↓
    context.writeAndFlush(MqttMessage.PINGRESP)

    DISCONNECT：

    收到DISCONNECT
            ↓
    context.close()
            ↓
    MqttConnectHandler.channelInactive()
            ↓
    ConnectionRegistry.remove(clientId)

    其他暂不支持的报文：

    当前只输出提示，
    尚未实现对应协议行为。

- NettyClientConnection

    ClientConnection的Netty实现。

    它是普通Java对象，
    不是Spring Bean。

    创建者：

    MqttConnectHandler.completeAuthentication()

    构造参数：

    clientId
        → CONNECT报文中的客户端标识

    Channel
        → 当前客户端的Netty网络连接

    send(BrokerMessage message)：

    检查channel.isActive()
            ↓
    把String payload转换成ByteBuf
            ↓
    创建QoS 0的MqttPublishMessage
            ↓
    channel.writeAndFlush(publishMessage)
            ↓
    MqttEncoder编码
            ↓
    如果是TLS Channel再经过SslHandler加密
            ↓
    目标MQTT客户端收到PUBLISH

    close()：

    channel.close()

## 9.TLS、mTLS和数据库认证的完整关系

    TLS、mTLS和MQTT用户名密码认证不是同一件事。

    TLS：
        → 加密网络传输
        → 客户端验证Broker服务器证书

    mTLS：
        → TLS基础上增加客户端证书
        → Broker验证客户端是否持有受信任证书

    MQTT数据库认证：
        → 检查CONNECT中的username和password
        → 查询mqtt_user表
        → BCrypt校验密码

    当前8883完整连接过程：

    MQTT客户端连接8883
            ↓
    NettyTlsMqttServer接受TCP连接
            ↓
    SslHandler执行TLS握手
            ↓
    客户端验证Broker服务器证书
            ↓
    Broker验证客户端证书
            ↓
    TLS握手成功
            ↓
    SslHandler解密数据
            ↓
    MqttDecoder解析CONNECT
            ↓
    MqttConnectHandler读取clientId、username、password
            ↓
    mqtt-auth线程查询MySQL并执行BCrypt
            ↓
    认证成功后切回EventLoop
            ↓
    登记ConnectionRegistry
            ↓
    返回成功CONNACK

    当前代码没有把客户端证书身份映射到数据库用户。

    所以：

    客户端证书验证成功
            ≠
    MQTT用户名密码认证成功

    两层都成功后客户端才会登记在线。

## 10.数据库持久化 infrastructure

- V1__create_mqtt_user_table.sql

    Flyway第一版迁移文件。

    创建：

    mqtt_user

    主要字段：

    id
        → MySQL自增主键

    username
        → MQTT登录用户名

    password_hash
        → BCrypt密码哈希

    enabled
        → 用户是否允许登录

    created_at
        → 创建时间

    updated_at
        → 修改时间

    username具有唯一约束。

- V2__create_mqtt_subscription_table.sql

    Flyway第二版迁移文件。

    创建：

    mqtt_subscription

    主要字段：

    id
    client_id
    topic_filter
    qos
    created_at
    updated_at

    数据库限制：

    同一个clientId和topicFilter不能重复
    qos只能是0、1、2

    当前已经接入：

    MqttSubscriptionEntity
    MqttSubscriptionRepository
    MqttSubscriptionService
    MqttSubscribeHandler
    MqttUnsubscribeHandler

- V3__create_mqtt_message_table.sql

    Flyway第三版迁移文件。

    创建：

    mqtt_message

    主要字段：

    id
        → MySQL自增主键

    publisher_client_id
        → 发布消息的clientId

    publisher_username
        → 发布时登录的用户名快照

    topic
        → PUBLISH的Topic Name

    payload
        → LONGBLOB原始Payload字节

    payload_size
        → Payload字节数量

    qos
        → 消息QoS

    retain_flag
        → Retain标志

    dup_flag
        → DUP标志

    packet_id
        → QoS 1或2的报文编号，QoS 0为null

    received_at
        → MySQL生成的接收时间

    索引支持：

    按Topic和时间查询
    按发布客户端和时间查询
    按时间清理或归档

- MqttSubscriptionEntity

    JPA订阅实体。

    一个MqttSubscriptionEntity对象
            ↔
    mqtt_subscription表中的一行

    字段映射：

    id          → id
    clientId    → client_id
    topicFilter → topic_filter
    qos         → qos
    createdAt   → created_at
    updatedAt   → updated_at

    protected无参构造方法供Hibernate查询时使用。

    有参构造方法由MqttSubscriptionService
    保存新订阅时使用。

- MqttSubscriptionRepository

    继承：

    JpaRepository<MqttSubscriptionEntity, Long>

    运行时实际对象由Spring Data JPA生成。

    findByClientId(clientId)
        → 查询某个客户端保存的全部订阅

    findByClientIdAndTopicFilter(clientId, topicFilter)
        → 检查一条订阅是否已经存在

    deleteByClientIdAndTopicFilter(clientId, topicFilter)
        → 删除指定订阅
        → 返回删除行数

- MqttMessageEntity

    JPA消息历史实体。

    一个MqttMessageEntity对象
            ↔
    mqtt_message表中的一行PUBLISH消息

    保存：

    发布者clientId
    发布者username
    Topic
    原始byte[] Payload
    Payload大小
    QoS
    Retain标志
    DUP标志
    packetId
    接收时间

    构造方法会：

    Arrays.copyOf(payload)
            ↓
    保存Payload副本
            ↓
    避免外部修改原数组影响待保存数据

    getPayload()也返回副本，
    不直接暴露实体内部的可修改数组。

- MqttMessageRepository

    继承：

    JpaRepository<MqttMessageEntity, Long>

    当前没有额外查询方法。

    save(messageEntity)
            ↓
    Hibernate生成INSERT
            ↓
    写入mqtt_message
            ↓
    返回带MySQL主键的MqttMessageEntity

- MqttUserEntity

    JPA实体类。

    映射关系：

    MqttUserEntity对象
            ↔
    mqtt_user表中的一行

    字段映射：

    id           → id
    username     → username
    passwordHash → password_hash
    enabled      → enabled
    createdAt    → created_at
    updatedAt    → updated_at

    protected无参构造方法：

    供JPA和Hibernate创建实体对象

    public有参构造方法：

    供MqttUserManagementService创建新用户

    这个类只描述数据映射，
    不查询数据库，也不校验密码。

- MqttUserRepository

    MQTT用户数据库访问接口。

    继承：

    JpaRepository<MqttUserEntity, Long>

    声明类型：

    MqttUserRepository

    运行时实际对象：

    Spring Data JPA生成的Repository代理对象

    项目没有手写实现类，
    Spring会根据接口和方法名生成实现。

    findByUsername(username)：

    方法名被Spring Data解析
            ↓
    根据username字段查询
            ↓
    Hibernate/JPA生成查询
            ↓
    JDBC访问MySQL
            ↓
    返回Optional<MqttUserEntity>

    save(user)：

    接收MqttUserEntity
            ↓
    Hibernate生成INSERT或UPDATE
            ↓
    MySQL保存
            ↓
    返回保存后的实体

## 11.数据库后台线程模型

    Netty EventLoop负责网络事件，
    不能直接执行耗时的MySQL查询、写入和BCrypt。

    错误流程：

    Netty EventLoop
            ↓
    直接查询MySQL
            ↓
    等待数据库
            ↓
    同一EventLoop上的其他连接也被延迟

    当前正确流程：

    Netty EventLoop收到MQTT报文
            ↓
    提取并复制后台任务需要的普通Java数据
            ↓
    databaseExecutor.execute(Runnable)
            ↓
    mqtt-auth后台线程
            ↓
    调用对应Service访问MySQL
            ↓
    得到认证、订阅、取消订阅或消息保存结果
            ↓
    channel.eventLoop().execute(Runnable)
            ↓
    回到原Channel的EventLoop
            ↓
    更新连接状态、发送响应或执行消息路由

    当前共用这个线程池的流程：

    CONNECT
        → 查询用户、BCrypt认证、自动注册
        → 返回CONNACK

    SUBSCRIBE
        → 保存mqtt_subscription和内存订阅
        → 返回SUBACK

    UNSUBSCRIBE
        → 删除数据库和内存订阅
        → 返回UNSUBACK

    PUBLISH
        → 保存mqtt_message
        → 保存成功后路由消息

    注意：

    方法名中写Background不会自动切换线程。

    真正切换到后台线程的是：

    Executor.execute(...)

    真正切回Netty线程的是：

    context.channel().eventLoop().execute(...)
    或context.executor().execute(...)

## 12.旧Socket教学代码

    当前broker.socket.enabled=false，
    所以旧SocketBrokerServer不会由Spring启动。

    这些类保留用于对照学习：

    普通阻塞Socket
            ↔
    Netty异步网络模型

- SocketAcceptDemo

    独立main方法的多客户端Socket实验。

    它不是Spring Bean。

    调用：

    new ServerSocket(1883)
            ↓
    accept()等待客户端
            ↓
    每个客户端创建一个Thread
            ↓
    handleClient(socket)
            ↓
    InputStream.read()
            ↓
    OutputStream.write()

    这是一个连接一个线程的教学模型，
    不是当前正式MQTT入口。

- SocketBrokerServer

    Spring管理的文字协议Socket Broker教学版本。

    只有：

    broker.socket.enabled=true

    Spring才会创建。

    启动：

    @PostConstruct start()
            ↓
    创建mqtt-socket-accept线程
            ↓
    acceptLoop()
            ↓
    ServerSocket监听broker.mqtt.port

    客户端连接：

    accept()
            ↓
    为客户端创建独立线程
            ↓
    handleClient(socket)
            ↓
    第一行必须是CONNECT <clientId>
            ↓
    new SocketClientConnection(clientId, socket)
            ↓
    ConnectionRegistry.register()
            ↓
    后续文字命令交给SocketCommandHandler

    客户端断开：

    finally
            ↓
    ConnectionRegistry.remove(clientId)
            ↓
    connection.close()

    如果它和NettyMqttServer同时监听相同端口，
    会发生端口冲突，所以当前保持关闭。

- SocketCommandHandler

    解析旧Socket教学文字命令。

    直接依赖：

    SubscriptionRegistry
    MessageRouter

    SUBSCRIBE命令：

    SUBSCRIBE <topicFilter>
            ↓
    new Subscription(clientId, topicFilter)
            ↓
    SubscriptionRegistry.add()

    PUBLISH命令：

    PUBLISH <topic> <payload>
            ↓
    new BrokerMessage(topic, payload)
            ↓
    MessageRouter.route()

    它处理的是教学文字协议，
    不是真正的MQTT二进制报文。

- SocketClientConnection

    ClientConnection的普通Socket实现。

    创建者：

    SocketBrokerServer

    send(BrokerMessage)：

    BrokerMessage
            ↓
    转换成教学文字
            ↓
    MESSAGE <topic> <payload>\n
            ↓
    OutputStream.write()
            ↓
    Socket客户端

    send()使用synchronized，
    避免多个线程同时写同一个OutputStream导致消息混乱。

## 13.四条完整业务数据流

### 13.1 MQTT CONNECT和数据库认证

    MQTT客户端
            ↓
    1883普通TCP或8883 TLS
            ↓
    MqttDecoder
            ↓
    MqttConnectHandler.channelRead0()
            ↓
    读取clientId、username、password、accessMode
            ↓
    mqttAuthenticationExecutor
            ↓
    MqttUserAuthenticationService.authenticate()
            ↓
    MqttUserRepository.findByUsername()
            ↓
    MySQL mqtt_user
            ↓
    PasswordEncoder.matches()
            ↓
    MqttUserAuthenticationResult
            ↓
    切回Channel EventLoop
            ↓
    completeAuthentication()
            ↓
    ConnectionRegistry.register()
            ↓
    CONNACK

### 13.2 MQTT SUBSCRIBE

    MQTT客户端发送SUBSCRIBE
            ↓
    MqttDecoder
            ↓
    MqttSubscribeHandler
            ↓
    检查AUTHENTICATED
            ↓
    从Channel读取CLIENT_ID
            ↓
    读取Topic Filter
            ↓
    mqttAuthenticationExecutor
            ↓
    MqttSubscriptionService.saveSubscription()
            ↓
    MqttSubscriptionRepository.save()
            ↓
    MySQL mqtt_subscription
            ↓
    SubscriptionRegistry.add()
            ↓
    切回Channel EventLoop
            ↓
    返回SUBACK

### 13.3 MQTT UNSUBSCRIBE

    MQTT客户端发送UNSUBSCRIBE
            ↓
    MqttDecoder
            ↓
    MqttUnsubscribeHandler
            ↓
    检查AUTHENTICATED
            ↓
    读取CLIENT_ID、packetId和Topic Filter
            ↓
    mqttAuthenticationExecutor
            ↓
    MqttSubscriptionService.removeSubscription()
            ↓
    MqttSubscriptionRepository.deleteByClientIdAndTopicFilter()
            ↓
    删除MySQL订阅
            ↓
    SubscriptionRegistry.remove()
            ↓
    删除内存订阅
            ↓
    切回Channel EventLoop
            ↓
    返回UNSUBACK

### 13.4 MQTT PUBLISH持久化和消息下行

    发布客户端发送PUBLISH
            ↓
    MqttDecoder
            ↓
    MqttPublishHandler
            ↓
    检查AUTHENTICATED和FULL_ACCESS
            ↓
    读取username、topic、QoS、标志和Payload
            ↓
    把Payload复制成byte[]
            ↓
    mqttAuthenticationExecutor
            ↓
    MqttMessagePersistenceService.saveMessage()
            ↓
    MqttMessageRepository.save()
            ↓
    MySQL mqtt_message
            ↓
    数据库事务提交成功
            ↓
    切回Channel EventLoop
            ↓
    byte[]暂时按UTF-8转换
            ↓
    创建BrokerMessage
            ↓
    MessageRouter.route()
            ↓
    SubscriptionRegistry.findMatching(topic)
            ↓
    得到匹配订阅
            ↓
    ConnectionRegistry.find(clientId)
            ↓
    得到ClientConnection
            ↓
    运行时实际对象NettyClientConnection
            ↓
    send(BrokerMessage)
            ↓
    创建QoS 0 MqttPublishMessage
            ↓
    Channel.writeAndFlush()
            ↓
    MqttEncoder
            ↓
    TLS连接再经过SslHandler
            ↓
    订阅客户端收到消息

## 14.Spring Bean和普通对象

    Spring Bean：

    Controllers
    Services
    Registries
    配置类
    Netty服务器
    MQTT Handlers
    SocketBrokerServer（配置开启时）
    PasswordEncoder
    SslContext（TLS开启时）
    authenticationExecutor
    MqttUserRepository运行时代理
    MqttSubscriptionRepository运行时代理
    MqttMessageRepository运行时代理

    普通Java对象：

    BrokerMessage
    BrokerStatus
    Subscription
    MqttUserEntity
    MqttSubscriptionEntity
    MqttMessageEntity
    NettyClientConnection
    SocketClientConnection
    每条Netty SocketChannel

    创建关系示例：

    Spring
            ↓
    创建MqttConnectHandler Bean
            ↓
    MqttConnectHandler认证成功
            ↓
    new NettyClientConnection()

    NettyClientConnection不是Bean，
    因为每条客户端连接都需要一个独立对象。

## 15.测试

- LearningApplicationTests

    使用：

    @SpringBootTest

    contextLoads()
            ↓
    尝试启动完整Spring应用上下文
            ↓
    检查Bean创建和依赖注入是否成功

    当前项目还没有为CONNECT、SUBSCRIBE、PUBLISH、
    TLS、数据库认证和消息路由编写完整自动化测试。

## 16.当前已经实现的功能

    Spring Boot和Spring MVC HTTP接口
    Broker配置绑定
    Spring Bean生命周期观察
    Netty普通MQTT 1883入口
    Netty TLS 8883入口
    mTLS客户端证书校验
    MQTT CONNECT和CONNACK
    MySQL用户名密码认证
    BCrypt密码哈希
    8883新用户自动注册
    1883只读访问模式
    SUBSCRIBE和SUBACK
    订阅同时保存到MySQL和内存
    UNSUBSCRIBE和UNSUBACK
    取消订阅同时删除MySQL和内存记录
    精确Topic订阅
    QoS 0 PUBLISH
    PUBLISH消息历史持久化
    原始二进制Payload保存到mqtt_message
    数据库保存成功后再路由消息
    内存消息路由
    Netty客户端下行发送
    PINGREQ和PINGRESP
    DISCONNECT和断线清理
    Flyway mqtt_user表
    Flyway mqtt_subscription表及JPA访问
    Flyway mqtt_message表及JPA访问

## 17.当前限制和下一步边界

    当前还没有实现：

    Topic通配符+和#
    Topic ACL
    QoS 1和PUBACK
    Retained Message
    持久会话
    离线消息
    完整Keep Alive超时检查
    重复clientId登录时关闭旧连接
    客户端证书身份与数据库用户映射
    客户端重连时自动调用loadSubscriptions恢复订阅
    MQTT消息历史查询接口
    MQTT消息清理和归档
    完整自动化测试
    生产级日志、监控和异常处理

    当前需要记住：

    1883虽然没有TLS，
    但仍然要求数据库用户名密码认证。

    8883先完成mTLS，
    再完成MQTT用户名密码认证。

    TLS认证回答：
    这条连接是否安全、证书是否可信。

    数据库认证回答：
    CONNECT中的用户是否允许登录。

    ACL以后回答：
    这个用户允许发布或订阅哪些Topic。

    三者不能混为一件事。
