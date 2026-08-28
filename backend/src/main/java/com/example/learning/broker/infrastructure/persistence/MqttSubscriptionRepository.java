package com.example.learning.broker.infrastructure.persistence;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

/**
 * MQTT订阅数据库访问接口。
 * 本接口负责操作mqtt_subscription表。
 * Spring启动时会自动创建它的代理对象，
 * 所以不需要手动编写实现类，也不能使用new创建。
 */
public interface MqttSubscriptionRepository
        extends JpaRepository<MqttSubscriptionEntity, Long> {

    List<MqttSubscriptionEntity> findByClientId(
            String clientId
    );

    Optional<MqttSubscriptionEntity>
    findByClientIdAndTopicFilter(
            String clientId,
            String topicFilter
    );
    long deleteByClientIdAndTopicFilter(
            String clientId,
            String topicFilter
    );
}
