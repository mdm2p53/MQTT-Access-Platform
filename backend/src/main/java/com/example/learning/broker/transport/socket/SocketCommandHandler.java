package com.example.learning.broker.transport.socket;

import com.example.learning.broker.domain.Subscription;

import org.springframework.stereotype.Component;

import com.example.learning.broker.application.MessageRouter;
import com.example.learning.broker.application.SubscriptionRegistry;
import com.example.learning.broker.domain.BrokerMessage;

@Component
public class SocketCommandHandler {
    private final SubscriptionRegistry subscriptionRegistry;
    private final MessageRouter messageRouter;
    public SocketCommandHandler (SubscriptionRegistry subscriptionRegistry,MessageRouter messageRouter){
        this.subscriptionRegistry=subscriptionRegistry;
        this.messageRouter=messageRouter;
    }
    public void handle(
        String clientId,
        String line
    ){
        if (line.startsWith("SUBSCRIBE ")){
            handleSubscribe(clientId, line);
            return;
        }
        if (line.startsWith("PUBLISH ")){
            handlePublish(clientId, line);
            return;
        }
        System.out.println("收到未知命令,clientId:"
            +clientId
            +"命令："
            +line
        );
    }
    private void handleSubscribe(
        String clientId,
        String line
    ){
        String prefix = "SUBSCRIBE ";
        String topicFilter =line.substring(prefix.length()).trim();
        if (topicFilter.isBlank()) {
            System.out.println(
                "订阅失败,Topic不能为空,clientId="
                + clientId
            );
            return;
        }
        Subscription subscription =new Subscription(clientId,topicFilter);
        subscriptionRegistry.add(subscription);
        System.out.println("该topic订阅成功,clientId:"
                        + clientId
                        + ",topicFilter="
                        + topicFilter
        );

    }
    private void handlePublish(
            String clientId,
            String line
    ) {
        String prefix = "PUBLISH ";
        String commandBody = line
                .substring(prefix.length())
                .trim();
        int firstSpaceIndex =
                commandBody.indexOf(' ');
        if (firstSpaceIndex < 0) {
            System.out.println(
                    "发布失败，命令格式应为："
                            + "PUBLISH <topic> <payload>"
            );
            return;
        }
        String topic = commandBody
                .substring(0, firstSpaceIndex)
                .trim();
        String payload = commandBody
                .substring(firstSpaceIndex + 1)
                .trim();

        if (topic.isBlank() || payload.isBlank()) {
            System.out.println(
                    "发布失败,Topic和payload不能为空"
            );
            return;
        }
        BrokerMessage message =
                new BrokerMessage(
                        topic,
                        payload
                );

        System.out.println(
                "收到客户端发布命令,clientId="
                        + clientId
                        + ",topic="
                        + topic
                        + ",payload="
                        + payload
        );
        messageRouter.route(message);
    }
}
