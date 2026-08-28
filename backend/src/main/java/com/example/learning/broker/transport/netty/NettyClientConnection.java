package com.example.learning.broker.transport.netty;

import com.example.learning.broker.domain.BrokerMessage;
import com.example.learning.broker.transport.ClientConnection;
import io.netty.buffer.ByteBuf;
import io.netty.buffer.Unpooled;
import io.netty.channel.Channel;
import io.netty.handler.codec.mqtt.MqttMessageBuilders;
import io.netty.handler.codec.mqtt.MqttPublishMessage;
import io.netty.handler.codec.mqtt.MqttQoS;

import java.nio.charset.StandardCharsets;

public class NettyClientConnection implements ClientConnection{
    private final String clientId;
    private final Channel channel;
    public NettyClientConnection(String clientId,Channel channel){
        this.clientId=clientId;
        this.channel=channel;
    }
    @Override
    public String clientId() {
        return clientId;
    }
    @Override
    public void send(BrokerMessage message){
        if(!channel.isActive()){
            throw new IllegalStateException("客户端已断开链接:"+clientId);
        }
            ByteBuf payloadBuffer =
                Unpooled.copiedBuffer(
                        message.payload(),
                        StandardCharsets.UTF_8);
             MqttPublishMessage publishMessage =
                MqttMessageBuilders.publish()
                    .topicName(message.topic())
                    .qos(MqttQoS.AT_MOST_ONCE)
                    .retained(false)
                    .payload(payloadBuffer)
                    .build();
            channel.writeAndFlush(publishMessage);

            System.out.println(
                "已通过Netty向客户端发送消息,clientId:"
                        + clientId
                        + ",topic:"
                        + message.topic());
    }
    @Override
    public void close(){
        channel.close();
    }
}
