package com.example.learning.broker.transport.netty;

import com.example.learning.broker.config.BrokerProperties;
import com.example.learning.broker.config.BrokerTlsProperties;
import io.netty.bootstrap.ServerBootstrap;
import io.netty.channel.Channel;
import io.netty.channel.ChannelFuture;
import io.netty.channel.ChannelInitializer;
import io.netty.channel.EventLoopGroup;
import io.netty.channel.MultiThreadIoEventLoopGroup;
import io.netty.channel.nio.NioIoHandler;
import io.netty.channel.socket.SocketChannel;
import io.netty.channel.socket.nio.NioServerSocketChannel;
import io.netty.handler.codec.mqtt.MqttDecoder;
import io.netty.handler.codec.mqtt.MqttEncoder;
import io.netty.handler.ssl.SslContext;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;
import org.springframework.context.annotation.DependsOn;

/**
 * MQTT over TLS 的 Netty 网络入口。
 *
 * <p>这个类负责监听 TLS 端口 8883，并为每条新连接建立
 * “TLS 解密 → MQTT 解码 → MQTT 业务处理”的 Pipeline。
 * 就比普通的server多了个TLS解密
 */
@Component
@DependsOn("mqttClientStatusStartupCleaner")
@ConditionalOnProperty(
        prefix = "broker.mqtt.tls",
        name = "enabled",
        havingValue = "true"
)
public class NettyTlsMqttServer {
    private final BrokerTlsProperties tlsProperties;//配置文件
    private final BrokerProperties brokerProperties;
    private final SslContext sslContext;            //业务实现
    private final MqttConnectHandler mqttConnectHandler;
    private final MqttSubscribeHandler mqttSubscribeHandler;
    private final MqttUnsubscribeHandler mqttUnsubscribeHandler;
    private final MqttPublishHandler mqttPublishHandler;
    private final MqttControlPacketHandler mqttControlPacketHandler;
    private EventLoopGroup bossGroup;
    private EventLoopGroup workerGroup;
    private Channel serverChannel;
    public NettyTlsMqttServer(
            BrokerTlsProperties tlsProperties,
            BrokerProperties brokerProperties,
            SslContext sslContext,
            MqttConnectHandler mqttConnectHandler,
            MqttSubscribeHandler mqttSubscribeHandler,
            MqttUnsubscribeHandler mqttUnsubscribeHandler,
            MqttPublishHandler mqttPublishHandler,
            MqttControlPacketHandler mqttControlPacketHandler
    ) {
        this.tlsProperties = tlsProperties;
        this.brokerProperties = brokerProperties;
        this.sslContext = sslContext;
        this.mqttConnectHandler = mqttConnectHandler;
        this.mqttSubscribeHandler = mqttSubscribeHandler;
        this.mqttUnsubscribeHandler = mqttUnsubscribeHandler;
        this.mqttPublishHandler = mqttPublishHandler;
        this.mqttControlPacketHandler = mqttControlPacketHandler;
    }
    @PostConstruct
    public void start() throws InterruptedException {
        bossGroup = new MultiThreadIoEventLoopGroup(
                1,
                NioIoHandler.newFactory()
        );

        workerGroup = new MultiThreadIoEventLoopGroup(
                NioIoHandler.newFactory()
        );

        ServerBootstrap bootstrap = new ServerBootstrap();

        bootstrap.group(bossGroup, workerGroup);
        bootstrap.channel(NioServerSocketChannel.class);

        bootstrap.childHandler(
                new ChannelInitializer<SocketChannel>() {
                    @Override
                    protected void initChannel(
                            SocketChannel socketChannel
                    ) {
                        socketChannel.attr(MqttChannelAttributes.ACCESS_MODE)
                            .set(MqttConnectionAccessMode.FULL_ACCESS);
                        socketChannel.pipeline()
                            .addLast("sslHandler",sslContext.newHandler(socketChannel.alloc()));
                        socketChannel.pipeline()
                            .addLast(
                                "mqttDecoder",
                                new MqttDecoder(
                                    brokerProperties.getMaxPacketBytes()
                                )
                            );
                        socketChannel.pipeline()
                            .addLast("mqttEncoder",MqttEncoder.INSTANCE);
                        socketChannel.pipeline()
                            .addLast("mqttConnectHandler",mqttConnectHandler);
                        socketChannel.pipeline()
                            .addLast("mqttSubscribeHandler",mqttSubscribeHandler);
                        socketChannel.pipeline()
                            .addLast("mqttUnsubscribeHandler",mqttUnsubscribeHandler);
                        socketChannel.pipeline()
                            .addLast("mqttPublishHandler",mqttPublishHandler);
                        socketChannel.pipeline()
                            .addLast("mqttControlPacketHandler",mqttControlPacketHandler);
                    }
                }
        );

        int tlsPort = tlsProperties.getPort();
        ChannelFuture bindFuture =
                bootstrap.bind(tlsPort);
        bindFuture.sync();
        serverChannel = bindFuture.channel();
        System.out.println(
                "Netty MQTT TLS服务器已启动,监听端口:"
                        + tlsPort
        );
    }
    @PreDestroy
    public void stop() {
        if (serverChannel != null) {
            serverChannel.close()
                    .syncUninterruptibly();
        }

        if (workerGroup != null) {
            workerGroup.shutdownGracefully()
                    .syncUninterruptibly();
        }

        if (bossGroup != null) {
            bossGroup.shutdownGracefully()
                    .syncUninterruptibly();
        }

        System.out.println(
                "Netty MQTT TLS服务器已经关闭"
        );
    }
}
