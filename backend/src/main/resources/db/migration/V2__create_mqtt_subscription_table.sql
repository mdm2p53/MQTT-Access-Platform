-- MQTT订阅表：保存客户端订阅的Topic Filter。
CREATE TABLE mqtt_subscription
(
    -- 数据库内部主键，由MySQL自动生成。
    id BIGINT NOT NULL AUTO_INCREMENT,

    -- MQTT客户端标识，来自CONNECT报文中的clientId。
    client_id VARCHAR(128) NOT NULL,

    -- 客户端订阅的Topic Filter，例如demo/topic、sensor/+或sensor/#。
    topic_filter VARCHAR(255) NOT NULL,

    -- 客户端请求的订阅QoS。
    -- 当前Broker只实现QoS 0，但数据库先允许保存0、1、2。
    qos TINYINT NOT NULL DEFAULT 0,

    -- 订阅首次创建时间。
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- 订阅发生修改时自动更新时间。
    updated_at TIMESTAMP NOT NULL
        DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (id),

    -- 同一个客户端不能重复保存完全相同的Topic Filter。
    CONSTRAINT uk_subscription_client_topic
        UNIQUE (client_id, topic_filter),

    -- QoS只能是MQTT规定的0、1、2。
    CONSTRAINT chk_subscription_qos
        CHECK (qos BETWEEN 0 AND 2)
);