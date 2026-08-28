package com.example.learning.broker.infrastructure.persistence;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.LocalDateTime;

/**
 * MQTT订阅数据库实体。
 * 一个MqttSubscriptionEntity对象，
 * 对应mqtt_subscription表中的一行数据。
 * 本类只负责Java字段与数据库列的映射，
 * 不负责处理SUBSCRIBE报文、Topic匹配和消息路由。
 */
@Entity
@Table(name = "mqtt_subscription")
public class MqttSubscriptionEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "id")
    private Long id;

    @Column(
            name = "client_id",
            nullable = false,
            length = 128
    )
    private String clientId;

    @Column(
            name = "topic_filter",
            nullable = false,
            length = 255
    )
    private String topicFilter;

    @Column(name = "qos", nullable = false)
    private int qos;

    @Column(
            name = "created_at",
            nullable = false,
            insertable = false,
            updatable = false
    )
    private LocalDateTime createdAt;

    @Column(
            name = "updated_at",
            nullable = false,
            insertable = false,
            updatable = false
    )
    private LocalDateTime updatedAt;

    protected MqttSubscriptionEntity() {
    }

    public MqttSubscriptionEntity(
            String clientId,
            String topicFilter,
            int qos
    ) {
        this.clientId = clientId;
        this.topicFilter = topicFilter;
        this.qos = qos;
    }

    public Long getId() {
        return id;
    }

    public String getClientId() {
        return clientId;
    }

    public String getTopicFilter() {
        return topicFilter;
    }

    public int getQos() {
        return qos;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public LocalDateTime getUpdatedAt() {
        return updatedAt;
    }
}