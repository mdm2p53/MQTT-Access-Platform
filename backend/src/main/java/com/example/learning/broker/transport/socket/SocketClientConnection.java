package com.example.learning.broker.transport.socket;

import com.example.learning.broker.domain.BrokerMessage;
import com.example.learning.broker.transport.ClientConnection;

import java.io.IOException;
import java.io.OutputStream;
import java.net.Socket;
import java.nio.charset.StandardCharsets;


public class SocketClientConnection
        implements ClientConnection {

    private final String clientId;

    private final Socket socket;

    private final OutputStream output;

    public SocketClientConnection(
            String clientId,
            Socket socket) throws IOException {

        this.clientId = clientId;
        this.socket = socket;
        this.output = socket.getOutputStream();
    }

    @Override
    public String clientId() {
        return clientId;
    }

    @Override
    public synchronized void send(BrokerMessage message) {

        String text =
                "MESSAGE "
                + message.topic()
                + " "
                + message.payload()
                + "\n";

        try {
            byte[] data =
                    text.getBytes(StandardCharsets.UTF_8);

            output.write(data);
            output.flush();

        } catch (IOException exception) {
            throw new IllegalStateException(
                    "向客户端发送消息失败：" + clientId,
                    exception
            );
        }
    }

    @Override
    public void close() {
        try {
            socket.close();
        } catch (IOException exception) {
            System.out.println(
                    "关闭客户端连接失败："
                            + clientId
                            + "，原因："
                            + exception.getMessage()
            );
        }
    }
}