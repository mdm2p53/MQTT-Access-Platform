-- MQTT消息历史表。
--
-- 所有客户端发布的PUBLISH消息都保存到这里，
-- 不管是否存在订阅者，也不管消息是否为Retained。
CREATE TABLE mqtt_message
(
    -- 数据库内部主键。
    id BIGINT NOT NULL AUTO_INCREMENT,

    -- 发布消息的MQTT客户端标识。
    publisher_client_id VARCHAR(128) NOT NULL,

    -- 发布者登录Broker时使用的用户名。
    --
    -- 保存用户名快照后，即使以后用户资料发生变化，
    -- 仍然可以知道历史消息最初由谁发布。
    publisher_username VARCHAR(64) NOT NULL,

    -- MQTT PUBLISH报文中的Topic Name。
    topic VARCHAR(255) NOT NULL,

    -- MQTT Payload原始字节。
    --
    -- JSON文本会以UTF-8字节保存；
    -- 图片和其他二进制数据也可以原样保存。
    payload LONGBLOB NOT NULL,

    -- Payload的字节数量。
    --
    -- 单独保存长度后，统计消息大小时不需要读取整个LONGBLOB。
    payload_size INT UNSIGNED NOT NULL,

    -- MQTT服务质量等级：0、1或2。
    qos TINYINT UNSIGNED NOT NULL,

    -- PUBLISH报文是否设置Retain标志。
    retain_flag BOOLEAN NOT NULL DEFAULT FALSE,

    -- PUBLISH报文是否设置DUP重复投递标志。
    dup_flag BOOLEAN NOT NULL DEFAULT FALSE,

    -- QoS 1和QoS 2使用的报文编号。
    --
    -- 当前只实现QoS 0，所以暂时允许为NULL。
    packet_id INT UNSIGNED NULL,

    -- Broker收到消息的时间，保留到微秒。
    received_at TIMESTAMP(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    PRIMARY KEY (id),

    -- 方便按照Topic和时间查询消息历史。
    INDEX idx_mqtt_message_topic_time
        (topic, received_at),

    -- 方便查询某个客户端发布过的消息。
    INDEX idx_mqtt_message_client_time
        (publisher_client_id, received_at),

    -- 方便按照时间清理或归档历史消息。
    INDEX idx_mqtt_message_received_at
        (received_at),

    -- MQTT QoS只能是0、1、2。
    CONSTRAINT chk_mqtt_message_qos
        CHECK (qos BETWEEN 0 AND 2),

    -- packetId如果存在，必须位于MQTT允许的1～65535范围。
    CONSTRAINT chk_mqtt_message_packet_id
        CHECK (
            packet_id IS NULL
            OR packet_id BETWEEN 1 AND 65535
        )
);
