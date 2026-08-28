package com.example.learning.broker.transport.socket;

import java.io.IOException;
import java.net.ServerSocket;
import java.net.Socket;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import org.springframework.stereotype.Component;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;

import com.example.learning.broker.application.ConnectionRegistry;
import com.example.learning.broker.config.BrokerProperties;

import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
@ConditionalOnProperty(
        prefix = "broker.socket",
        name = "enabled",
        havingValue = "true",
        matchIfMissing = false
)
@Component
public class SocketBrokerServer {
    private final BrokerProperties brokerProperties;
    private final ConnectionRegistry connectionRegistry;
    private final SocketCommandHandler socketCommandHandler;
    private volatile boolean running;
    private volatile ServerSocket serverSocket;
    public SocketBrokerServer(BrokerProperties brokerProperties,ConnectionRegistry connectionRegistry,SocketCommandHandler socketCommandHandler){
        this.brokerProperties=brokerProperties;
        this.connectionRegistry=connectionRegistry;
        this.socketCommandHandler=socketCommandHandler;
    }
    @PostConstruct
    public void start(){
        running=true;
        Thread acceptThread=new Thread(
            this::acceptLoop,"mqtt-socket-accept"
        );
        acceptThread.start();
    }
    private void acceptLoop(){
        try {
            serverSocket=new ServerSocket(brokerProperties.getPort());
            System.out.println("Socket Broker 已启动，正在监听端口");
            while(running){
                Socket clientSocket=serverSocket.accept();
                System.out.println("有新的客户端链接请求"+clientSocket.getRemoteSocketAddress());
                Thread clientThread = new Thread(
                () -> handleClient(clientSocket),
                "mqtt-client-"+clientSocket.getPort()
                );
                clientThread.setDaemon(true);
                clientThread.start();
            }
        }catch(IOException exception){
            if (running) {
                System.out.println("Socket Broker 运行异常"+exception.getMessage());
            }
        }
    }
   private void handleClient(Socket clientSocket) {
    String clientId=null;
    SocketClientConnection connection=null;
    try {
        BufferedReader reader = new BufferedReader(
                new InputStreamReader(
                        clientSocket.getInputStream(),
                        StandardCharsets.UTF_8
                )
        );
        String firstLine = reader.readLine();
        if (firstLine ==null){
            System.out.println("客户端未发送身份命令就断开");
            return;
        }
        String connectPrefix="CONNECT ";
        if (!firstLine.startsWith(connectPrefix)){
            System.out.println(
                "无效的客户端身份命令："+firstLine
            );
            return;
        }
        clientId=firstLine
                .substring(connectPrefix.length())
                .trim();
            if (clientId.isBlank()){
                System.out.println("clientId 不能为空");
                return;
            }
        connection=new SocketClientConnection(clientId, clientSocket);
        connectionRegistry.register(connection);
        System.out.println(
                "客户端已登记在线："
                        + clientId
        );
        String nextLine;
        while ((nextLine=reader.readLine())!=null) {
            System.out.println(
                "收到客户端命令:"
                    +nextLine
            );
            socketCommandHandler.handle(
            clientId,
            nextLine
            );

        }

    } catch (IOException exception) {
        System.out.println(
                "客户端通信异常："
                        + exception.getMessage()
        );
    }finally{
        if (connection!=null){
            connectionRegistry.remove(clientId);
            connection.close();
            System.out.println("客户端已经离线："+clientId);
        }else {
            try{
                clientSocket.close();
            }catch(IOException exception){
                System.out.println(
                    "关闭认证客户端链接失败："
                    +exception.getMessage()
                );
            }
        }
    }
}
    @PreDestroy
    public void stop(){
        running=false;
           if (serverSocket != null && !serverSocket.isClosed()) {
            try {
                serverSocket.close();
            } catch (IOException exception) {
                System.out.println(
                        "关闭 Socket Broker 时发生异常："
                                + exception.getMessage()
                );
            }
        }
    }
}
