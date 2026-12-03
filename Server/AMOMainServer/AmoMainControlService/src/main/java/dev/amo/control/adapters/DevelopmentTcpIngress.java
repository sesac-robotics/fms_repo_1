package dev.amo.control.adapters;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PreDestroy;
import java.io.IOException;
import java.net.ServerSocket;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.boot.web.servlet.context.ServletWebServerApplicationContext;
import org.springframework.context.annotation.Profile;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

/** Starts the existing development Web and read-only FMS connections. */
@Component
@Profile("demo")
final class DevelopmentTcpIngress {
  private final int webPort;
  private final int fmsPort;
  private final ControlTcpListener listener;
  private ServerSocket web;
  private ServerSocket fms;

  DevelopmentTcpIngress(
      ObjectMapper json,
      @Value("${amo.tcp.web-port}") int webPort,
      @Value("${amo.tcp.admin-port}") int fmsPort) {
    this.webPort = webPort;
    this.fmsPort = fmsPort;
    listener = new ControlTcpListener(json);
  }

  @EventListener
  void start(ApplicationReadyEvent event) throws IOException {
    var context = (ServletWebServerApplicationContext) event.getApplicationContext();
    bindDevelopmentPorts(context.getWebServer().getPort());
  }

  BoundPorts bindDevelopmentPorts(int privateHttpPort) throws IOException {
    var adapter = new ControlHttpAdapter(privateHttpPort);
    try {
      web = listener.listen(webPort, request -> adapter.handle(request, false));
      fms = listener.listen(fmsPort, request -> adapter.handle(request, true));
      return new BoundPorts(web.getLocalPort(), fms.getLocalPort());
    } catch (IOException | RuntimeException failure) {
      stop();
      throw failure;
    }
  }

  record BoundPorts(int webPort, int adminPort) {}

  @PreDestroy
  void stop() {
    ControlTcpListener.close(web);
    ControlTcpListener.close(fms);
    listener.close();
  }
}
