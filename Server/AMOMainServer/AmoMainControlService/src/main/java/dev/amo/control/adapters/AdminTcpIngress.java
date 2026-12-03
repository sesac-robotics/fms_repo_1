package dev.amo.control.adapters;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PreDestroy;
import java.io.IOException;
import java.net.ServerSocket;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.boot.web.servlet.context.ServletWebServerApplicationContext;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

/** Starts the Main Control staff TCP endpoint behind the classroom TLS listener. */
@Component
final class AdminTcpIngress {
  private final int port;
  private final ControlTcpListener listener;
  private ServerSocket socket;

  AdminTcpIngress(ObjectMapper json, @Value("${amo.staff.tcp-port}") int port) {
    this.port = port;
    listener = new ControlTcpListener(json);
  }

  @EventListener
  void start(ApplicationReadyEvent event) throws IOException {
    var context = (ServletWebServerApplicationContext) event.getApplicationContext();
    var adapter = new ControlHttpAdapter(context.getWebServer().getPort());
    socket = listener.listen(port, adapter::handleAdmin);
  }

  @PreDestroy
  void stop() {
    ControlTcpListener.close(socket);
    listener.close();
  }
}
