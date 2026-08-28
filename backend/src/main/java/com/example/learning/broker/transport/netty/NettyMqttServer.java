package com.example.learning.broker.transport.netty;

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
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import org.springframework.stereotype.Component;
import org.springframework.context.annotation.DependsOn;

import com.example.learning.broker.config.BrokerProperties;
@DependsOn("mqttClientStatusStartupCleaner")
@Component
public class NettyMqttServer {
    private final BrokerProperties brokerProperties;
    private EventLoopGroup bossGroup;
    private EventLoopGroup workerGroup;
    private Channel serverChannel;
    private final MqttConnectHandler mqttConnectHandler;
    private final MqttSubscribeHandler mqttSubscribeHandler;
    private final MqttUnsubscribeHandler mqttUnsubscribeHandler;
    private final MqttPublishHandler mqttPublishHandler;
    private final MqttControlPacketHandler mqttControlPacketHandler;
    public NettyMqttServer(
        BrokerProperties brokerProperties,
        MqttConnectHandler mqttConnectHandler,
        MqttSubscribeHandler mqttSubscribeHandler,
        MqttUnsubscribeHandler mqttUnsubscribeHandler,
        MqttPublishHandler mqttPublishHandler,
        MqttControlPacketHandler mqttControlPacketHandler
    ){
        this.brokerProperties=brokerProperties;
        this.mqttConnectHandler=mqttConnectHandler;
        this.mqttSubscribeHandler=mqttSubscribeHandler;
        this.mqttUnsubscribeHandler=mqttUnsubscribeHandler;
        this.mqttPublishHandler=mqttPublishHandler;
        this.mqttControlPacketHandler=mqttControlPacketHandler;
    }
    @PostConstruct
    public void start()throws InterruptedException{
        bossGroup = new MultiThreadIoEventLoopGroup(
        1,
        NioIoHandler.newFactory());
        workerGroup = new MultiThreadIoEventLoopGroup(
        NioIoHandler.newFactory());
        ServerBootstrap bootstrap = new ServerBootstrap();
        bootstrap.group(bossGroup,workerGroup);
        bootstrap.channel(NioServerSocketChannel.class);
        bootstrap.childHandler(new ChannelInitializer<SocketChannel>(){
            @Override
            protected void initChannel(SocketChannel socketChannel){
                socketChannel.attr(MqttChannelAttributes.ACCESS_MODE)
                    .set(MqttConnectionAccessMode.READ_ONLY);
                socketChannel.pipeline()
                    .addLast(
                        "mqttDecoder",
                        new MqttDecoder(brokerProperties.getMaxPacketBytes())
                    );
                socketChannel.pipeline()
                    .addLast("mqttEncoder", MqttEncoder.INSTANCE);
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
        });
        int port = brokerProperties.getPort();
        ChannelFuture bindFuture = bootstrap.bind(port);
        bindFuture.sync(); //等待端口绑定完成再执行
        serverChannel = bindFuture.channel();
        System.out.println("Netty-Mqtt服务器已启动,监听端口："+port);
    }
    @PreDestroy
    public void stop(){
        if (serverChannel != null) {
            serverChannel.close().syncUninterruptibly();
        }

        if (workerGroup != null) {
            workerGroup.shutdownGracefully().syncUninterruptibly();
        }

        if (bossGroup != null) {
            bossGroup.shutdownGracefully().syncUninterruptibly();
        }

        System.out.println("Netty MQTT服务器已经关闭");
    }
}
