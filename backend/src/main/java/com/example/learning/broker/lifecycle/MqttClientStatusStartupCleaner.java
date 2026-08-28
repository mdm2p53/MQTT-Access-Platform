package com.example.learning.broker.lifecycle;

import com.example.learning.broker.application.MqttClientStatusService;
import jakarta.annotation.PostConstruct;
import org.springframework.stereotype.Component;

/**
 * Broker启动时的客户端在线状态清理器。
 *
 * 该类是Spring Bean，负责：
 * 在Netty开始接受新连接之前，
 * 清理上一次异常退出遗留的online=true状态。
 */
@Component
public class MqttClientStatusStartupCleaner {
    private final MqttClientStatusService clientStatusService;
    public MqttClientStatusStartupCleaner(
            MqttClientStatusService clientStatusService
    ) {
        this.clientStatusService = clientStatusService;
    }

//在启动时清理遗留在线状态
    @PostConstruct
    public void cleanStaleOnlineStatuses() {
        int clearedCount =
                clientStatusService
                        .markAllOfflineOnBrokerStartup();

        System.out.println(
                "Broker启动时已清理遗留在线状态,数量:"
                        + clearedCount
        );
    }
}