package com.example.learning.broker.application;

import com.example.learning.broker.domain.Subscription;
import com.example.learning.broker.infrastructure.persistence.MqttSubscriptionEntity;
import com.example.learning.broker.infrastructure.persistence.MqttSubscriptionRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.util.Optional;

/**
 * MQTT订阅业务类。
 *
 * 主要职责：
 * 1. 校验订阅参数；
 * 2. 把订阅保存到MySQL；
 * 3. 从MySQL读取客户端以前保存的订阅。
 */
@Service
public class MqttSubscriptionService {

    private final MqttSubscriptionRepository subscriptionRepository;//用来操作mqtt_subscription表
    private final SubscriptionRegistry subscriptionRegistry;//用来操作内存中的订阅
    public MqttSubscriptionService(
            MqttSubscriptionRepository subscriptionRepository,
            SubscriptionRegistry subscriptionRegistry
    ) {
        this.subscriptionRepository = subscriptionRepository;
        this.subscriptionRegistry = subscriptionRegistry;
    }


    public Subscription saveSubscription(
            String clientId,
            String topicFilter,
            int qos
    ) {
        validateSubscription(
                clientId,
                topicFilter,
                qos
        );

        /*
         * 先查询数据库，避免同一个客户端重复保存相同Topic。
         * Optional有值表示已经存在；
         * Optional.empty()表示需要创建新记录。
         */
        Optional<MqttSubscriptionEntity> existingEntity =
                subscriptionRepository
                        .findByClientIdAndTopicFilter(
                                clientId,
                                topicFilter
                        );

        if (existingEntity.isEmpty()) {
            MqttSubscriptionEntity newEntity =
                    new MqttSubscriptionEntity(
                            clientId,
                            topicFilter,
                            qos
                    );

            subscriptionRepository.save(newEntity);
        }

        Subscription subscription =
                new Subscription(
                        clientId,
                        topicFilter
                );

        subscriptionRegistry.add(subscription);

        return subscription;
    }

    @Transactional
    public boolean removeSubscription(
            String clientId,
            String topicFilter
    ) {
        validateSubscription(
                clientId,
                topicFilter,
                0
        );
        long deletedRows =
                subscriptionRepository
                        .deleteByClientIdAndTopicFilter(
                                clientId,
                                topicFilter
                        );

        boolean removedFromMemory =
                subscriptionRegistry.remove(
                        clientId,
                        topicFilter
                );

        return deletedRows > 0 || removedFromMemory;
    }


    private void validateSubscription(
            String clientId,
            String topicFilter,
            int qos
    ) {
        validateClientId(clientId);

        if (topicFilter == null || topicFilter.isEmpty()) {
            throw new IllegalArgumentException(
                    "Topic Filter不能为空"
            );
        }

        if (topicFilter.length() > 255) {
            throw new IllegalArgumentException(
                    "Topic Filter长度不能超过255个字符"
            );
        }

        if (qos != 0) {
            throw new IllegalArgumentException(
                    "当前Broker只支持QoS 0订阅"
            );
        }
    }

    private void validateClientId(String clientId) {
        if (clientId == null || clientId.isEmpty()) {
            throw new IllegalArgumentException(
                    "clientId不能为空"
            );
        }

        if (clientId.length() > 128) {
            throw new IllegalArgumentException(
                    "clientId长度不能超过128个字符"
            );
        }
    }
}