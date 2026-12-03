package dev.amo.control.adapters;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import org.apache.catalina.connector.Connector;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.web.embedded.tomcat.TomcatServletWebServerFactory;
import org.springframework.boot.web.server.WebServerFactoryCustomizer;
import org.springframework.boot.web.servlet.FilterRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.Ordered;
import org.springframework.web.filter.OncePerRequestFilter;

/** Exposes only staff routes on a dedicated loopback connector for HTTPS ingress. */
@Configuration
class StaffBrowserIngress {
  private final int port;
  private final boolean adminWeb;

  StaffBrowserIngress(
      @Value("${amo.staff.http-port}") int port,
      @Value("${amo.staff.web-enabled:false}") boolean adminWeb) {
    if (port < 1 || port > 65535) {
      throw new IllegalArgumentException("Staff HTTP port must be in [1, 65535]");
    }
    this.port = port;
    this.adminWeb = adminWeb;
  }

  @Bean
  WebServerFactoryCustomizer<TomcatServletWebServerFactory> staffConnector() {
    return factory -> {
      var connector = new Connector(TomcatServletWebServerFactory.DEFAULT_PROTOCOL);
      connector.setPort(port);
      connector.setProperty("address", "127.0.0.1");
      factory.addAdditionalTomcatConnectors(connector);
    };
  }

  @Bean
  FilterRegistrationBean<OncePerRequestFilter> staffIngressFilter() {
    OncePerRequestFilter filter =
        new OncePerRequestFilter() {
          @Override
          protected void doFilterInternal(
              HttpServletRequest request,
              HttpServletResponse response,
              jakarta.servlet.FilterChain chain)
              throws jakarta.servlet.ServletException, IOException {
            if (request.getLocalPort() == port
                && !StaffRoutes.browser(request.getMethod(), request.getRequestURI(), adminWeb)) {
              response.setStatus(HttpServletResponse.SC_NOT_FOUND);
              return;
            }
            chain.doFilter(request, response);
          }
        };
    var registration = new FilterRegistrationBean<>(filter);
    registration.setOrder(Ordered.HIGHEST_PRECEDENCE);
    return registration;
  }
}
