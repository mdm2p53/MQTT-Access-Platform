package com.example.learning.broker.transport.netty;

import io.netty.channel.ChannelHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.SimpleChannelInboundHandler;
import io.netty.handler.codec.mqtt.MqttMessage;
import io.netty.handler.codec.mqtt.MqttMessageType;
import org.springframework.stereotype.Component;
@Component
@ChannelHandler.Sharable
public class MqttControlPacketHandler extends SimpleChannelInboundHandler<MqttMessage> {
    @Override
    protected void channelRead0(ChannelHandlerContext context,MqttMessage mqttMessage){
        Boolean authenticated = context.channel()
                .attr(MqttChannelAttributes.AUTHENTICATED)
                .get();

        if (!Boolean.TRUE.equals(authenticated)) {
            System.out.println(
                    "未认证连接发送MQTT控制报文,连接将被关闭"
            );
            context.close();
            return;
        }
        String clientId=
            context.channel()
                    .attr(MqttChannelAttributes.CLIENT_ID)
                    .get();
        if (clientId==null){
            System.out.println(
                    "收到MQTT控制报文,但连接没有clientId");
            context.close();
            return;
        }
    MqttMessageType messageType=mqttMessage.fixedHeader().messageType();
        switch (messageType) {
            case PINGREQ->{
                context.writeAndFlush(MqttMessage.PINGRESP);

                System.out.println("收到PINGREQ并已发送PINGRESP,clientId:"+ clientId);
            }
            case DISCONNECT->{
                System.out.println("收到DISCONNECT,准备关闭连接,clientId:"+ clientId);
                context.close();
            }
            default -> {
                System.out.println(
                        "当前暂不支持MQTT报文类型:"
                                + messageType
                                + ",clientId:"
                                + clientId);
            }
        }
    }
    @Override
    public void exceptionCaught(
            ChannelHandlerContext context,
            Throwable cause) {
        System.out.println(
                "处理MQTT控制报文时发生异常:"
                        + cause.getMessage());
        context.close();
    }
}
