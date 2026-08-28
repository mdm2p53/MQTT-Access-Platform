package com.example.learning.broker.transport.netty;

import com.example.learning.broker.application.ConnectionRegistry;
import com.example.learning.broker.application.MqttClientStatusService;
import com.example.learning.broker.application.MqttUserAuthenticationResult;
import com.example.learning.broker.application.MqttUserAuthenticationService;
import com.example.learning.broker.transport.ClientConnection;
import com.example.learning.broker.application.MqttUserManagementService;
import io.netty.channel.ChannelFutureListener;
import io.netty.channel.ChannelHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.SimpleChannelInboundHandler;
import io.netty.handler.codec.mqtt.MqttConnAckMessage;
import io.netty.handler.codec.mqtt.MqttConnectMessage;
import io.netty.handler.codec.mqtt.MqttConnectReturnCode;
import io.netty.handler.codec.mqtt.MqttMessageBuilders;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Component;
import org.springframework.dao.DataIntegrityViolationException;

import java.net.InetSocketAddress;
import java.net.SocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;

/**
 * 处理MQTT CONNECT报文。
 *
 * 主要职责：
 * 1. 从CONNECT中读取clientId、username和password；
 * 2. 把数据库认证交给专用线程池；
 * 3. 判断用户端口 8883端口可以注册新用户
 * 3. 认证成功后登记在线连接；
 * 4. 根据认证结果发送CONNACK。
 */
@Component
@ChannelHandler.Sharable
public class MqttConnectHandler
        extends SimpleChannelInboundHandler<MqttConnectMessage> {
    private final ConnectionRegistry connectionRegistry;
    private final MqttUserAuthenticationService authenticationService;
    private final MqttUserManagementService userManagementService;
    private final MqttClientStatusService clientStatusService;
    private final Executor authenticationExecutor;

    /*
     * authenticationService负责认证已有用户；
     * userManagementService负责在8883自动注册新用户；
     * authenticationExecutor负责让数据库操作离开Netty EventLoop；
     * connectionRegistry负责在认证成功后登记在线连接。
     */
    public MqttConnectHandler(
            ConnectionRegistry connectionRegistry,
            MqttUserAuthenticationService authenticationService,
            MqttUserManagementService userManagementService,
            MqttClientStatusService clientStatusService,
            @Qualifier("mqttAuthenticationExecutor")
            Executor authenticationExecutor
    ) {
        this.connectionRegistry = connectionRegistry;
        this.authenticationService = authenticationService;
        this.userManagementService = userManagementService;
        this.clientStatusService = clientStatusService;
        this.authenticationExecutor = authenticationExecutor;
    }

    @Override
    protected void channelRead0(
            ChannelHandlerContext context,
            MqttConnectMessage connectMessage
    ) {
        //如果已经收到过CONNECT，就直接关闭异常连接。
        Boolean connectReceived = context.channel()
                .attr(MqttChannelAttributes.CONNECT_RECEIVED)
                .get();

        if (Boolean.TRUE.equals(connectReceived)) {
            System.out.println(
                    "同一条连接重复发送CONNECT,连接将被关闭"
            );
            context.close();
            return;
        }

        context.channel()
                .attr(MqttChannelAttributes.CONNECT_RECEIVED)
                .set(true);

        String clientId =
                connectMessage.payload().clientIdentifier();
        //读取连接的ACCESS_MODE 也就代表着连接属于哪个端口
        String username = extractUsername(connectMessage);
        String rawPassword = extractPassword(connectMessage);
        MqttConnectionAccessMode accessMode =
                context.channel()
                        .attr(MqttChannelAttributes.ACCESS_MODE)
                        .get();

        if (accessMode == null) {
            System.out.println(
                    "MQTT连接缺少访问模式,连接将被拒绝"
            );
            sendRejectedConnAckAndClose(
                    context,
                    MqttConnectReturnCode
                            .CONNECTION_REFUSED_SERVER_UNAVAILABLE
            );
            return;
        }

        System.out.println(
                "收到MQTT CONNECT,clientId:" + clientId
        );

        //拒绝空clientId。
        if (clientId == null || clientId.isBlank()) {
            System.out.println("MQTT clientId不能为空");

            sendRejectedConnAckAndClose(
                    context,
                    MqttConnectReturnCode
                            .CONNECTION_REFUSED_IDENTIFIER_REJECTED
            );
            return;
        }
        //Netty为每一条Channel生成唯一编号，防止同一个clientId的连接互相覆盖。
        String connectionId =
                context.channel().id().asLongText();

        SocketAddress localAddress =
                context.channel().localAddress();

        if (!(localAddress instanceof InetSocketAddress inetAddress)) {
            System.out.println(
                    "无法识别Broker监听地址,连接将被拒绝"
            );

            sendRejectedConnAckAndClose(
                    context,
                    MqttConnectReturnCode
                            .CONNECTION_REFUSED_SERVER_UNAVAILABLE
            );
            return;
        }

        int listenerPort = inetAddress.getPort();

        SocketAddress clientRemoteAddress =
                context.channel().remoteAddress();

        String remoteAddress =
                clientRemoteAddress == null
                        ? null
                        : clientRemoteAddress.toString();

        try {
            //把MySQL的认证工作交给后台线程（execute）
            authenticationExecutor.execute(
                    () -> authenticateInBackground(
                            context,
                            clientId,
                            username,
                            rawPassword,
                            accessMode,
                            connectionId,
                            listenerPort,
                            remoteAddress
                    )
            );
        } catch (RejectedExecutionException exception) {
            //线程和等待队列都满了，不能阻塞EventLoop，只能暂时拒绝连接
            System.out.println(
                    "认证线程池繁忙，暂时拒绝客户端:"
                            + clientId
            );

            sendRejectedConnAckAndClose(
                    context,
                    MqttConnectReturnCode
                            .CONNECTION_REFUSED_SERVER_UNAVAILABLE
            );
        }
    }

    //从CONNECT报文中读取用户名
    private String extractUsername(
            MqttConnectMessage connectMessage
    ) {
        if (!connectMessage.variableHeader().hasUserName()) {
            return null;
        }
        String username =
                connectMessage.payload().userName();
        return username == null ? null : username.trim();
    }

    //从CONNECT报文中读取密码
    private String extractPassword(
            MqttConnectMessage connectMessage
    ) {
        if (!connectMessage.variableHeader().hasPassword()) {
            return null;
        }

        byte[] passwordBytes =
                connectMessage.payload().passwordInBytes();

        if (passwordBytes == null) {
            return null;
        }

        return new String(
                passwordBytes,
                StandardCharsets.UTF_8
        );
    }

    /**
     * 在mqtt-auth线程中执行认证或注册。
     * 数据库查询和BCrypt计算都可能耗时，
     * 所以这些工作不能放在Netty EventLoop线程中执行。
     * 后台工作完成后，再把结果交回当前Channel的EventLoop。
     */
    private void authenticateInBackground(
            ChannelHandlerContext context,
            String clientId,
            String username,
            String rawPassword,
            MqttConnectionAccessMode accessMode,
            String connectionId,
            int listenerPort,
            String remoteAddress
    ) {
        final MqttUserAuthenticationResult result;

        try {
            result = authenticateOrRegister(
                    username,
                    rawPassword,
                    accessMode
            );

        //认证或注册成功后，登记在线状态。
            if (result == MqttUserAuthenticationResult.SUCCESS) {
                clientStatusService.markOnline(
                        clientId,
                        connectionId,
                        username,
                        accessMode.name(),
                        listenerPort,
                        remoteAddress
                );

                //上线记录成功后先把clientId放入Channel属性/
                context.channel()
                        .attr(MqttChannelAttributes.CLIENT_ID)
                        .set(clientId);

                //如果客户端在后台认证期间断开连接，就把上线记录改为离线。
                if (!context.channel().isActive()) {
                    clientStatusService.markOffline(
                            clientId,
                            connectionId
                    );
                    return;
                }
            }

        } catch (RuntimeException exception) {
            System.out.println(
                    "MQTT认证、注册或记录上线状态时发生数据库异常:"
                            + exception.getMessage()
            );

            context.channel().eventLoop().execute(
                    () -> {
                        if (context.channel().isActive()) {
                            sendRejectedConnAckAndClose(
                                    context,
                                    MqttConnectReturnCode
                                            .CONNECTION_REFUSED_SERVER_UNAVAILABLE
                            );
                        }
                    }
            );
            return;
        }

        //回到当前Channel的EventLoop更新认证状态、登记连接并发送CONNACK
        context.channel().eventLoop().execute(
                () -> completeAuthentication(
                        context,
                        clientId,
                        username,
                        result
                )
        );
    }

    /**
     * 认证已有用户，或者为8883连接创建新用户。
     * 调用者是authenticateInBackground()。
     * 方法运行在mqtt-auth线程中，可以安全访问MySQL和执行BCrypt。
     */
    private MqttUserAuthenticationResult authenticateOrRegister(
            String username,
            String rawPassword,
            MqttConnectionAccessMode accessMode
    ) {
        // 无论客户端从哪个端口连接，都先查询已有用户并校验密码。
        MqttUserAuthenticationResult result =
                authenticationService.authenticate(
                        username,
                        rawPassword
                );

        /*
         * SUCCESS、BAD_CREDENTIALS或DISABLED都会直接返回。
         * 尤其是密码错误时，绝不能自动注册或覆盖已有用户的密码。
         */
        if (result
                != MqttUserAuthenticationResult.USER_NOT_FOUND) {
            return result;
        }

        /*
         * 只有“用户不存在 + 8883完全访问模式”才允许自动注册。
         * 1883的READ_ONLY连接只能使用数据库中已经存在的用户。
         */
        if (accessMode
                != MqttConnectionAccessMode.FULL_ACCESS) {
            return MqttUserAuthenticationResult.USER_NOT_FOUND;
        }

        try {
            /*
             * createUser()会校验用户名和密码、计算BCrypt哈希，
             * 然后把新用户保存到MySQL。
             */
            Long userId = userManagementService.createUser(
                    username,
                    rawPassword
            );

            System.out.println(
                    "8883客户端自动注册MQTT用户成功,id:"
                            + userId
                            + ",username:"
                            + username
            );

            return MqttUserAuthenticationResult.SUCCESS;
        } catch (IllegalArgumentException
                | DataIntegrityViolationException exception) {
            /*
             * 两个客户端可能同时注册同一个用户名：
             * 第一个保存成功，第二个可能遇到重复用户名异常。
             * 此时重新认证一次；密码相同会成功，密码不同会失败。
             *
             * 参数不合法时重新认证也只会得到失败结果，
             * 不会把无效用户错误地登记为在线。
             */
            return authenticationService.authenticate(
                    username,
                    rawPassword
            );
        }
    }

    /**
     * 在Netty EventLoop中完成认证的最后处理。
     *
     * @param result 后台线程返回的认证或注册结果
     */
    private void completeAuthentication(
            ChannelHandlerContext context,
            String clientId,
            String username,
            MqttUserAuthenticationResult result
    ) {
        /*
         * 数据库处理期间客户端可能已经断开。
         * 已断开的Channel不再登记，也不再发送CONNACK。
         */
        if (!context.channel().isActive()) {
            return;
        }

        if (result != MqttUserAuthenticationResult.SUCCESS) {
            System.out.println(
                    "MQTT连接认证失败,clientId:"
                            + clientId
                            + ",result:"
                            + result
            );

            MqttConnectReturnCode returnCode;

            if (result
                    == MqttUserAuthenticationResult.DISABLED) {
                returnCode = MqttConnectReturnCode
                        .CONNECTION_REFUSED_NOT_AUTHORIZED;
            } else {
                /*
                 * USER_NOT_FOUND和BAD_CREDENTIALS对客户端使用相同返回码，
                 * 避免客户端根据返回信息探测用户名是否存在。
                 */
                returnCode = MqttConnectReturnCode
                        .CONNECTION_REFUSED_BAD_USER_NAME_OR_PASSWORD;
            }

            sendRejectedConnAckAndClose(
                    context,
                    returnCode
            );
            return;
        }

        //只有认证或注册成功，才保存Channel身份并登记在线连接。
        context.channel()
                .attr(MqttChannelAttributes.CLIENT_ID)
                .set(clientId);

        context.channel()
                .attr(MqttChannelAttributes.USERNAME)
                .set(username);

        context.channel()
                .attr(MqttChannelAttributes.AUTHENTICATED)
                .set(true);

        ClientConnection connection =
                new NettyClientConnection(
                        clientId,
                        context.channel()
                );

        connectionRegistry.register(connection);

        System.out.println(
                "MQTT客户端认证并登记成功,clientId:"
                        + clientId
                        + ",username:"
                        + username
        );

        sendAcceptedConnAck(context, clientId);
    }
        //发送认证成功的CONNACK。
    private void sendAcceptedConnAck(
            ChannelHandlerContext context,
            String clientId
    ) {
        MqttConnAckMessage connAckMessage =
                MqttMessageBuilders.connAck()
                        .returnCode(
                                MqttConnectReturnCode
                                        .CONNECTION_ACCEPTED
                        )
                        .sessionPresent(false)
                        .build();

        context.writeAndFlush(connAckMessage);

        System.out.println(
                "已向客户端发送成功CONNACK,clientId:"
                        + clientId
        );
    }

    //发送失败CONNACK，并在发送完成后关闭连接。
    private void sendRejectedConnAckAndClose(
            ChannelHandlerContext context,
            MqttConnectReturnCode returnCode
    ) {
        MqttConnAckMessage connAckMessage =
                MqttMessageBuilders.connAck()
                        .returnCode(returnCode)
                        .sessionPresent(false)
                        .build();

        context.writeAndFlush(connAckMessage)
                .addListener(ChannelFutureListener.CLOSE);
    }

    //Channel断开时，从在线连接注册表删除客户端。
    @Override
    public void channelInactive(
            ChannelHandlerContext context
    ) {
        String clientId = context.channel()
                .attr(MqttChannelAttributes.CLIENT_ID)
                .get();

        /*
         * 认证失败的连接没有设置CLIENT_ID，
         * 所以不会错误地操作ConnectionRegistry。
         */
        if (clientId != null) {
            connectionRegistry.remove(clientId);

            System.out.println(
                    "Netty客户端已移除在线登记,clientId:"
                            + clientId
            );

            String connectionId =
                    context.channel().id().asLongText();

            try {
                /*
                 * markOffline()会执行数据库UPDATE，
                 * 所以不能直接在当前Netty EventLoop中调用。
                 */
                authenticationExecutor.execute(
                        () -> markOfflineInBackground(
                                clientId,
                                connectionId
                        )
                );
            } catch (RejectedExecutionException exception) {
                /*
                 * Channel此时已经断开，不能再拒绝或关闭连接。
                 * 如果任务被拒绝，下次Broker启动时会统一清理
                 * 数据库中遗留的online=true状态。
                 */
                System.out.println(
                        "客户端下线数据库任务被拒绝，clientId:"
                                + clientId
                );
            }

        }

        context.fireChannelInactive();
    }

    /**
     * 在数据库后台线程中更新客户端下线状态。
     *
     * Repository会同时比较clientId和connectionId。
     * 如果同一个clientId已经重新建立新连接，
     * 旧连接的下线事件不会把新连接误改成离线。
     */
    private void markOfflineInBackground(
            String clientId,
            String connectionId
    ) {
        try {
            boolean changed =
                    clientStatusService.markOffline(
                            clientId,
                            connectionId
                    );

            if (changed) {
                System.out.println(
                        "MySQL客户端状态已改为离线，clientId:"
                                + clientId
                );
            } else {
                System.out.println(
                        "忽略旧连接的下线更新，clientId:"
                                + clientId
                );
            }
        } catch (RuntimeException exception) {
            System.out.println(
                    "记录客户端下线状态失败，clientId:"
                            + clientId
                            + "，原因:"
                            + exception.getMessage()
            );
        }
    }


    //网络处理发生未捕获异常时关闭连接
    @Override
    public void exceptionCaught(
            ChannelHandlerContext context,
            Throwable cause
    ) {
        System.out.println(
                "处理MQTT连接时发生异常:"
                        + cause.getMessage()
        );

        context.close();
    }
}
