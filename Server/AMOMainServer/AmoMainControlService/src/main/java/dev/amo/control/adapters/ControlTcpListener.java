package dev.amo.control.adapters;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.Semaphore;

/** Owns bounded loopback listeners and one framed exchange per accepted socket. */
final class ControlTcpListener implements AutoCloseable {
  private static final System.Logger LOG = System.getLogger(ControlTcpListener.class.getName());
  private final ObjectMapper json;
  private final ExecutorService work = Executors.newVirtualThreadPerTaskExecutor();
  private final Semaphore connections = new Semaphore(32);

  ControlTcpListener(ObjectMapper json) {
    this.json = json;
  }

  @FunctionalInterface
  interface Exchange {
    ControlWire.Response handle(ControlWire.Request request)
        throws IOException, InterruptedException;
  }

  ServerSocket listen(int port, Exchange exchange) throws IOException {
    var server = new ServerSocket();
    try {
      server.bind(new InetSocketAddress("127.0.0.1", port), 32);
      work.execute(() -> accept(server, exchange));
      return server;
    } catch (IOException | RuntimeException failure) {
      server.close();
      throw failure;
    }
  }

  private void accept(ServerSocket server, Exchange exchange) {
    while (!server.isClosed()) {
      try {
        Socket client = server.accept();
        if (!connections.tryAcquire()) {
          client.close();
          continue;
        }
        try {
          work.execute(() -> handle(client, exchange));
        } catch (RejectedExecutionException stopped) {
          connections.release();
          client.close();
          return;
        }
      } catch (IOException failure) {
        if (!server.isClosed()) {
          LOG.log(System.Logger.Level.WARNING, "Local TCP accept failed");
        }
      }
    }
  }

  private void handle(Socket client, Exchange exchange) {
    try (client) {
      client.setSoTimeout(10_000);
      var input = new DataInputStream(client.getInputStream());
      var output = new DataOutputStream(client.getOutputStream());
      ControlWire.Response result;
      try {
        var request = ControlWire.read(input, json);
        result = exchange.handle(request);
      } catch (IllegalArgumentException invalid) {
        result = ControlWire.Response.error(400, "INVALID_CONTROL_REQUEST");
      }
      ControlWire.write(output, json, result);
    } catch (IOException failure) {
      LOG.log(System.Logger.Level.DEBUG, "Local TCP exchange closed");
    } catch (InterruptedException interrupted) {
      Thread.currentThread().interrupt();
    } finally {
      connections.release();
    }
  }

  @Override
  public void close() {
    work.shutdownNow();
  }

  static void close(ServerSocket socket) {
    if (socket == null) {
      return;
    }
    try {
      socket.close();
    } catch (IOException failure) {
      LOG.log(System.Logger.Level.DEBUG, "Local TCP listener was closed");
    }
  }
}
