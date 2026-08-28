package com.example.learning.broker.application;

import com.example.learning.broker.infrastructure.persistence.MqttMessageEntity;
import com.example.learning.broker.infrastructure.persistence.MqttMessageRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 负责：
 * 1. 检查准备保存的消息数据是否合法。
 * 2. 创建MqttMessageEntity数据库实体。
 * 3. 调用Repository把消息写入MySQL。
 */
@Service
public class MqttMessagePersistenceService {
    private final MqttMessageRepository messageRepository;
    public MqttMessagePersistenceService(
            MqttMessageRepository messageRepository
    ) {
        this.messageRepository = messageRepository;
    }

    /**
     * 保存一条Broker收到的MQTT PUBLISH消息。
     * 调用者：
     * MqttPublishHandler。
     * 返回值：
     * 返回MySQL为这条消息生成的主键id。
     * @Transactional表示：
     * 这个方法中的数据库写入处于一个事务中。
     * 方法正常完成后提交事务；抛出运行时异常时回滚事务。
     */
    @Transactional
    public Long saveMessage(
            String publisherClientId,
            String publisherUsername,
            String topic,
            byte[] payload,
            int qos,
            boolean retainFlag,
            boolean duplicateFlag,
            Integer packetId
    ) {
        // 保存前先检查数据，避免把明显错误的数据交给数据库。
        validateMessage(
                publisherClientId,
                publisherUsername,
                topic,
                payload,
                qos,
                packetId
        );

        MqttMessageEntity messageEntity =
                new MqttMessageEntity(
                        publisherClientId,
                        publisherUsername,
                        topic,
                        payload,
                        qos,
                        retainFlag,
                        duplicateFlag,
                        packetId
                );

        MqttMessageEntity savedMessage =
                messageRepository.save(messageEntity);

        // MySQL生成的自增主键会被放回Entity对象中。
        return savedMessage.getId();
    }

    private void validateMessage(
            String publisherClientId,
            String publisherUsername,
            String topic,
            byte[] payload,
            int qos,
            Integer packetId
    ) {
        if (publisherClientId == null || publisherClientId.isEmpty()) {
            throw new IllegalArgumentException(
                    "保存MQTT消息失败：publisherClientId不能为空"
            );
        }

        // 与数据库publisher_client_id VARCHAR(128)保持一致。
        if (publisherClientId.length() > 128) {
            throw new IllegalArgumentException(
                    "保存MQTT消息失败：publisherClientId不能超过128个字符"
            );
        }

        if (publisherUsername == null || publisherUsername.isBlank()) {
            throw new IllegalArgumentException(
                    "保存MQTT消息失败：publisherUsername不能为空"
            );
        }

        // 与数据库publisher_username VARCHAR(64)保持一致。
        if (publisherUsername.length() > 64) {
            throw new IllegalArgumentException(
                    "保存MQTT消息失败：publisherUsername不能超过64个字符"
            );
        }

        if (topic == null || topic.isEmpty()) {
            throw new IllegalArgumentException(
                    "保存MQTT消息失败：topic不能为空"
            );
        }

        // 与数据库topic VARCHAR(255)保持一致。
        if (topic.length() > 255) {
            throw new IllegalArgumentException(
                    "保存MQTT消息失败：topic不能超过255个字符"
            );
        }

        if (payload == null) {
            throw new IllegalArgumentException(
                    "保存MQTT消息失败：payload不能为null"
            );
        }

        //当前Broker只完整支持QoS 0，
        if (qos != 0) {
            throw new IllegalArgumentException(
                    "保存MQTT消息失败：当前只支持QoS 0"
            );
        }

        // QoS 0的PUBLISH报文没有packetId。
        // 如果出现packetId，说明报文信息提取存在错误。
        if (packetId != null) {
            throw new IllegalArgumentException(
                    "保存MQTT消息失败：QoS 0消息的packetId必须为null"
            );
        }
    }
}
