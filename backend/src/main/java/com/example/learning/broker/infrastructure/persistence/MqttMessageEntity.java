package com.example.learning.broker.infrastructure.persistence;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Lob;
import jakarta.persistence.Table;

import java.time.LocalDateTime;
import java.util.Arrays;

// ===== 【本次新增文件：MQTT消息历史实体】 =====

/**
 * MQTT消息历史数据库实体。
 *
 * 一个MqttMessageEntity对象，
 * 对应mqtt_message表中的一行PUBLISH消息。
 *
 * 本类只负责Java字段和数据库列的映射，
 * 不负责解析MQTT报文、路由消息或发送消息。
 */
@Entity
@Table(name = "mqtt_message")
public class MqttMessageEntity {

    /**
     * 数据库主键，由MySQL的AUTO_INCREMENT生成。
     */
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "id")
    private Long id;

    /**
     * 发布消息的MQTT客户端标识。
     */
    @Column(
            name = "publisher_client_id",
            nullable = false,
            length = 128
    )
    private String publisherClientId;

    /**
     * 发布者登录Broker时使用的用户名。
     */
    @Column(
            name = "publisher_username",
            nullable = false,
            length = 64
    )
    private String publisherUsername;

    /**
     * MQTT PUBLISH报文中的Topic Name。
     */
    @Column(
            name = "topic",
            nullable = false,
            length = 255
    )
    private String topic;

    /**
     * MQTT Payload的原始字节。
     *
     * @Lob表示这是一个大型二进制字段；
     * columnDefinition明确对应MySQL的LONGBLOB。
     */
    @Lob
    @Column(
            name = "payload",
            nullable = false,
            columnDefinition = "LONGBLOB"
    )
    private byte[] payload;

    /**
     * Payload的字节数量。
     *
     * 该值由构造方法根据payload.length自动计算。
     */
    @Column(name = "payload_size", nullable = false)
    private int payloadSize;

    /**
     * MQTT消息的QoS：0、1或2。
     */
    @Column(name = "qos", nullable = false)
    private int qos;

    /**
     * PUBLISH报文是否设置Retain标志。
     */
    @Column(name = "retain_flag", nullable = false)
    private boolean retainFlag;

    /**
     * PUBLISH报文是否设置DUP重复标志。
     */
    @Column(name = "dup_flag", nullable = false)
    private boolean duplicateFlag;

    /**
     * QoS 1或QoS 2消息的packetId。
     *
     * QoS 0没有packetId，所以使用可以保存null的Integer。
     */
    @Column(name = "packet_id")
    private Integer packetId;

    /**
     * Broker收到消息的时间。
     *
     * 时间由MySQL生成，Java执行INSERT时不传入。
     */
    @Column(
            name = "received_at",
            nullable = false,
            insertable = false,
            updatable = false
    )
    private LocalDateTime receivedAt;

    /**
     * Hibernate从数据库查询消息时使用。
     */
    protected MqttMessageEntity() {
    }

    /**
     * 业务代码保存PUBLISH消息时使用。
     *
     * id和receivedAt由MySQL生成，
     * payloadSize根据payload自动计算。
     */
    public MqttMessageEntity(
            String publisherClientId,
            String publisherUsername,
            String topic,
            byte[] payload,
            int qos,
            boolean retainFlag,
            boolean duplicateFlag,
            Integer packetId
    ) {
        this.publisherClientId = publisherClientId;
        this.publisherUsername = publisherUsername;
        this.topic = topic;

        /*
         * 复制数组，避免调用者之后修改原数组，
         * 导致实体中等待保存的Payload也发生变化。
         */
        this.payload = Arrays.copyOf(
                payload,
                payload.length
        );

        this.payloadSize = payload.length;
        this.qos = qos;
        this.retainFlag = retainFlag;
        this.duplicateFlag = duplicateFlag;
        this.packetId = packetId;
    }

    public Long getId() {
        return id;
    }

    public String getPublisherClientId() {
        return publisherClientId;
    }

    public String getPublisherUsername() {
        return publisherUsername;
    }

    public String getTopic() {
        return topic;
    }

    /**
     * 返回Payload副本。
     *
     * 不把实体内部的可修改数组直接交给调用者。
     */
    public byte[] getPayload() {
        return Arrays.copyOf(
                payload,
                payload.length
        );
    }

    public int getPayloadSize() {
        return payloadSize;
    }

    public int getQos() {
        return qos;
    }

    public boolean isRetainFlag() {
        return retainFlag;
    }

    public boolean isDuplicateFlag() {
        return duplicateFlag;
    }

    public Integer getPacketId() {
        return packetId;
    }

    public LocalDateTime getReceivedAt() {
        return receivedAt;
    }
}

// ===== 【本次新增文件结束】 =====