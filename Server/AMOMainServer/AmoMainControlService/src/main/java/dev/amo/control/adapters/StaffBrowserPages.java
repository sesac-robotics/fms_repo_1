package dev.amo.control.adapters;

import java.nio.file.Path;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.config.annotation.ResourceHandlerRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

/** Serves the desktop sign-in page independently of the optional management UI. */
@Configuration
@RestController
class StaffBrowserPages implements WebMvcConfigurer {
  private final Path dist;
  private final boolean adminWeb;

  StaffBrowserPages(
      @Value("${amo.staff.browser-root}") String root,
      @Value("${amo.staff.web-enabled:false}") boolean adminWeb) {
    dist = Path.of(root).toAbsolutePath();
    this.adminWeb = adminWeb;
  }

  @Override
  public void addResourceHandlers(ResourceHandlerRegistry registry) {
    registry
        .addResourceHandler("/assets/**")
        .addResourceLocations(directory(dist.resolve("assets")));
    registry
        .addResourceHandler(
            "/amo-logo-*.png", "/amo-map-*.png", "/amode-map-*.svg", "/amode-map-*.png")
        .addResourceLocations(directory(dist));
  }

  @GetMapping("/desktop-sign-in")
  ResponseEntity<Resource> signIn() {
    return html("desktop-sign-in.html");
  }

  @GetMapping("/")
  ResponseEntity<Resource> workspace() {
    return adminWeb ? html("index.html") : ResponseEntity.notFound().build();
  }

  private ResponseEntity<Resource> html(String name) {
    var page = new FileSystemResource(dist.resolve(name));
    if (!page.isReadable()) {
      return ResponseEntity.notFound().build();
    }
    return ResponseEntity.ok()
        .contentType(MediaType.TEXT_HTML)
        .cacheControl(CacheControl.noStore())
        .body(page);
  }

  private static String directory(Path path) {
    String uri = path.toUri().toString();
    return uri.endsWith("/") ? uri : uri + "/";
  }
}
