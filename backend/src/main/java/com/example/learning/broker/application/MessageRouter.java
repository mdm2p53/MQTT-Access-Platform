package com.example.learning.broker.application;

import java.util.List;
import com.example.learning.broker.domain.Subscription;
import com.example.learning.broker.transport.ClientConnection;

import org.springframework.stereotype.Service;
import com.example.learning.broker.domain.BrokerMessage;
@Service
//消息路由器
public class MessageRouter {
    private final SubscriptionRegistry subscriptionRegistry;
    private final ConnectionRegistry connectionRegistry;

    public MessageRouter(
        SubscriptionRegistry subscriptionRegistry,
        ConnectionRegistry connectionRegistry
    ){
        this.subscriptionRegistry=subscriptionRegistry;
        this.connectionRegistry=connectionRegistry;
    }
    public void route (BrokerMessage message){
        System.out.println(
            "准备路由消息 topic="+message.topic()
            +", payload="+message.payload()
        );
        List<Subscription>matches =subscriptionRegistry.findMatching(message.topic());//在订阅表里找订阅这个topic的客户端 放到List<Subscription>里
        if (matches.isEmpty()){
            System.out.println("当前没有客户端订阅这个topic");
        }else{
            for(Subscription subscription:matches){
                ClientConnection connection=connectionRegistry.find(subscription.clientId());
                if (connection==null){
                    System.out.println("客户端当前不在线:"+subscription.clientId());
                }else{
                    connection.send(message);
                    System.out.println("消息已发送给客户端："+subscription.clientId());
                }
            }
        }
    }
}
