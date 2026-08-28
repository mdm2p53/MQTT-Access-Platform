package com.example.learning.broker.lifecycle;

import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import org.springframework.stereotype.Component;

/**
 * 用来观察Spring Bean的初始化和销毁过程。
 *
 * <p>这个类目前只用于学习，暂时不启动真正的MQTT服务器。</p>
 */
@Component
public class BrokerLifecycleObserver {

    /**
     * Spring创建好这个Bean后，自动调用该方法。
     */
    @PostConstruct
    public void onInitialized() {
        System.out.println("Broker生命周期Bean初始化完成");
    }

    /**
     * Spring容器关闭前，自动调用该方法。
     */
    @PreDestroy
    public void onDestroy() {
        System.out.println("Broker生命周期Bean准备销毁");
    }
}