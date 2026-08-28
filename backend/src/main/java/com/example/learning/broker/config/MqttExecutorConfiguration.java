package com.example.learning.broker.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

import java.util.concurrent.Executor;
import java.util.concurrent.ThreadPoolExecutor;

/**
 * MQTT数据库认证线程池配置。
 * 这个类只负责创建执行认证任务的线程池，
 * 它不负责查询数据库，也不负责判断密码是否正确。
 */
@Configuration
public class MqttExecutorConfiguration {

    @Bean(name = "mqttAuthenticationExecutor")
    public Executor mqttAuthenticationExecutor(
            @Value("${broker.authentication.executor.core-pool-size:4}")
            int corePoolSize,

            @Value("${broker.authentication.executor.max-pool-size:8}")
            int maxPoolSize,

            @Value("${broker.authentication.executor.queue-capacity:100}")
            int queueCapacity
    ) {
        ThreadPoolTaskExecutor executor =
                new ThreadPoolTaskExecutor();

        // 平时保留的认证工作线程数量。
        executor.setCorePoolSize(corePoolSize);

        // 认证任务很多时，允许增加到的最大线程数量。
        executor.setMaxPoolSize(maxPoolSize);

        // 所有线程都忙时，最多允许多少个认证任务排队。
        executor.setQueueCapacity(queueCapacity);

        // 方便从日志中看出代码正在认证线程中执行。
        executor.setThreadNamePrefix("mqtt-auth-");

        // 应用关闭时，给已经开始的认证任务一点完成时间。
        executor.setWaitForTasksToCompleteOnShutdown(true);
        executor.setAwaitTerminationSeconds(10);
        executor.setRejectedExecutionHandler(
                new ThreadPoolExecutor.AbortPolicy()
        );
        return executor;
    }
}
