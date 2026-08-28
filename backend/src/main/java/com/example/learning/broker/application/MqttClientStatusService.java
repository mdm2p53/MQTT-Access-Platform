package com.example.learning.broker.application;

import com.example.learning.broker.infrastructure.persistence.MqttClientStatusEntity;
import com.example.learning.broker.infrastructure.persistence.MqttClientStatusRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.Optional;

/**负责：
 * 1. 客户端认证成功后记录上线。
 * 2. 客户端断开后记录下线。
 * 3. Broker启动时清理上次异常退出留下的在线状态。
*/
@Service
public class MqttClientStatusService {
    private final MqttClientStatusRepository statusRepository;
    public MqttClientStatusService(
            MqttClientStatusRepository statusRepository
    ) {
        this.statusRepository = statusRepository;
    }

    //将一个已经认证成功的客户端标记为在线
    @Transactional
    public void markOnline(
            String clientId,
            String connectionId,
            String username,
            String accessMode,
            int listenerPort,
            String remoteAddress
    ) {
        validateOnlineInformation(
                clientId,
                connectionId,
                username,
                accessMode,
                listenerPort,
                remoteAddress
        );

        LocalDateTime connectedAt =
                LocalDateTime.now();

        //clientId是数据库主键，所以可以直接使用findById()查询。
        Optional<MqttClientStatusEntity> existingStatus =
                statusRepository.findById(clientId);

        if (existingStatus.isPresent()) {
            /*
             * 数据库已有这个clientId，
             * 说明该客户端以前连接过。
             */
            MqttClientStatusEntity status =
                    existingStatus.get();

            status.markOnline(
                    connectionId,
                    username,
                    accessMode,
                    listenerPort,
                    remoteAddress,
                    connectedAt
            );

            /*
             * 这里不需要手动调用save()。
             *
             * 因为status是当前事务从数据库查出的受管理实体，
             * JPA会在事务提交时检查字段变化并自动执行UPDATE。
             * 这叫作“脏检查”。
             */
            return;
        }

        /*
         * 数据库中还没有这个clientId，
         * 创建一个新的普通Java对象。
         */
        MqttClientStatusEntity newStatus =
                new MqttClientStatusEntity(
                        clientId,
                        connectionId,
                        username,
                        accessMode,
                        listenerPort,
                        remoteAddress,
                        connectedAt
                );

        // 新实体必须调用save()，让JPA执行INSERT。
        statusRepository.save(newStatus);
    }

    /**
     * 将指定的一次连接标记为离线。
     *
     * 返回true：
     * 当前连接成功被修改为离线。
     *
     * 返回false：
     * 数据库没有匹配的连接，可能是clientId已经重新上线，
     * 数据库中的connectionId已经变成了新连接。
     */
    @Transactional
    public boolean markOffline(
            String clientId,
            String connectionId
    ) {
        validateConnectionIdentity(
                clientId,
                connectionId
        );

        int affectedRows =
                statusRepository.markOfflineIfCurrentConnection(
                        clientId,
                        connectionId,
                        LocalDateTime.now()
                );

        return affectedRows == 1;
    }

    /**
     * Broker启动时清理遗留在线状态。
     *
     * 如果上一次应用被强制终止，
     * Netty可能没有机会触发channelInactive()。
     *
     * 返回值是本次被修改为离线的记录数量。
     */
    @Transactional
    public int markAllOfflineOnBrokerStartup() {
        return statusRepository.markAllOnlineClientsOffline(
                LocalDateTime.now()
        );
    }

    //检查上线数据是否符合数据库字段限制
    private void validateOnlineInformation(
            String clientId,
            String connectionId,
            String username,
            String accessMode,
            int listenerPort,
            String remoteAddress
    ) {
        validateConnectionIdentity(
                clientId,
                connectionId
        );

        if (username == null || username.isBlank()) {
            throw new IllegalArgumentException(
                    "记录客户端上线失败：username不能为空"
            );
        }

        if (username.length() > 64) {
            throw new IllegalArgumentException(
                    "记录客户端上线失败：username不能超过64个字符"
            );
        }

        if (
                !"READ_ONLY".equals(accessMode)
                && !"FULL_ACCESS".equals(accessMode)
        ) {
            throw new IllegalArgumentException(
                    "记录客户端上线失败：accessMode不合法"
            );
        }

        if (listenerPort < 1 || listenerPort > 65535) {
            throw new IllegalArgumentException(
                    "记录客户端上线失败：listenerPort范围必须是1～65535"
            );
        }

        if (
                remoteAddress != null
                && remoteAddress.length() > 255
        ) {
            throw new IllegalArgumentException(
                    "记录客户端上线失败：remoteAddress不能超过255个字符"
            );
        }
    }

    /**
     * 检查能够唯一确定一次连接的两个字段。
     */
    private void validateConnectionIdentity(
            String clientId,
            String connectionId
    ) {
        if (clientId == null || clientId.isEmpty()) {
            throw new IllegalArgumentException(
                    "客户端状态操作失败：clientId不能为空"
            );
        }

        if (clientId.length() > 128) {
            throw new IllegalArgumentException(
                    "客户端状态操作失败：clientId不能超过128个字符"
            );
        }

        if (connectionId == null || connectionId.isEmpty()) {
            throw new IllegalArgumentException(
                    "客户端状态操作失败：connectionId不能为空"
            );
        }

        if (connectionId.length() > 64) {
            throw new IllegalArgumentException(
                    "客户端状态操作失败：connectionId不能超过64个字符"
            );
        }
    }
}