package com.example.learning.broker.transport.socket;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * 多客户端Socket通信实验。
 *
 * <p>主线程只负责接受新连接，每个客户端由一个独立线程处理，
 * 因此多个客户端可以同时保持连接并发送消息。</p>
 *
 * <p>这是线程模型教学版本，不是最终Broker实现。
 * 最终项目会使用Netty管理大量长连接。</p>
 */
public class SocketAcceptDemo {

    public static void main(String[] args) throws IOException {

        /*
         * 创建一个ServerSocket并监听1883端口。
         *
         * 这个ServerSocket只负责接受新连接，
         * 不直接负责处理某个客户端的消息。
         */
        try (ServerSocket serverSocket = new ServerSocket(1883)) {

            System.out.println("服务器已启动，正在监听1883端口");

            /*
             * 只由当前监听线程修改，用来给客户端处理线程编号。
             *
             * 它不是在线客户端数量，因为客户端断开时没有减一。
             */
            int clientNumber = 0;

            /*
             * 外层循环不断接受新的客户端连接。
             *
             * 每次循环都会执行一次accept()。
             */
            while (true) {

                System.out.println("正在等待新的客户端连接");

                /*
                 * 没有客户端连接时，accept()会阻塞当前线程。
                 *
                 * 客户端连接成功后，返回代表这条连接的Socket对象。
                 */
                Socket clientSocket = serverSocket.accept();

                clientNumber++;

                System.out.println(
                        "接受客户端连接：" +
                        clientSocket.getRemoteSocketAddress()
                );

                /*
                 * 创建一个专门处理当前客户端的线程。
                 *
                 * Lambda表达式中的代码会在新线程中调用
                 * handleClient(clientSocket)。
                 */
                Thread clientThread = new Thread(
                        () -> handleClient(clientSocket),
                        "socket-client-" + clientNumber
                );

                /*
                 * start()启动新线程后会立即返回。
                 *
                 * 因此当前监听线程可以马上进入下一次循环，
                 * 继续执行accept()等待其他客户端。
                 *
                 * 注意：不能写成clientThread.run()。
                 * run()会在当前线程中执行，无法实现多客户端并发。
                 */
                clientThread.start();
            }
        }
    }

    /**
     * 处理一个客户端的所有消息。
     *
     * <p>这个方法会在独立的客户端线程中执行。
     * 每个客户端都有自己的Socket、输入流、输出流和缓冲区，
     * 不会与其他客户端共用这些对象。</p>
     *
     * @param clientSocket 当前客户端的TCP连接
     */
    private static void handleClient(Socket clientSocket) {

        /*
         * 提前保存客户端地址。
         *
         * Socket关闭后再读取地址信息可能不方便，
         * 所以进入资源关闭逻辑前先保存成字符串。
         */
        String clientAddress =
                String.valueOf(clientSocket.getRemoteSocketAddress());

        /*
         * try代码块结束后，会自动关闭：
         *
         * 1. OutputStream
         * 2. InputStream
         * 3. Socket
         */
        try (
                Socket socket = clientSocket;
                InputStream input = socket.getInputStream();
                OutputStream output = socket.getOutputStream()
        ) {
            System.out.println(
                    Thread.currentThread().getName() +
                    "开始处理客户端：" +
                    clientAddress
            );

            /*
             * 每个客户端线程都有独立的缓冲区。
             *
             * 当前教学版本每次最多读取1024字节。
             */
            byte[] buffer = new byte[1024];

            /*
             * 内层循环不断读取当前客户端发送的数据。
             */
            while (true) {

                /*
                 * 没有新数据时，只阻塞当前客户端线程。
                 *
                 * 监听线程和其他客户端线程不会被它阻塞。
                 */
                int length = input.read(buffer);

                /*
                 * read()返回-1，表示客户端已经正常关闭连接。
                 */
                if (length == -1) {
                    break;
                }

                /*
                 * 只转换本次实际读取的字节。
                 *
                 * 当前是文字通信实验，所以使用UTF-8转换。
                 * MQTT是二进制协议，后面不会直接转换成字符串。
                 */
                String message = new String(
                        buffer,
                        0,
                        length,
                        StandardCharsets.UTF_8
                );

                System.out.println(
                        Thread.currentThread().getName() +
                        "收到消息：" +
                        message
                );

                /*
                 * 创建回复内容并转换成UTF-8字节。
                 */
                byte[] response = (
                        "服务器已收到：" + message
                ).getBytes(StandardCharsets.UTF_8);

                /*
                 * 把回复发送给当前客户端。
                 */
                output.write(response);
                output.flush();
            }

        } catch (IOException exception) {

            /*
             * 某个客户端通信失败时，只结束这个客户端线程，
             * 不应该让整个监听服务器一起退出。
             */
            System.out.println(
                    "客户端通信异常：" +
                    clientAddress +
                    "，原因：" +
                    exception.getMessage()
            );

        } finally {

            /*
             * 无论客户端正常关闭还是发生异常，
             * 最后都会执行这里。
             */
            System.out.println(
                    "客户端连接结束：" + clientAddress
            );
        }
    }
}