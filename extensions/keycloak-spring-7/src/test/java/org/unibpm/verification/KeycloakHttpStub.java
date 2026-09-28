package org.unibpm.verification;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;
import org.camunda.bpm.extension.keycloak.plugin.KeycloakIdentityProviderPlugin;

/** Local HTTP contract fixture; it never contacts a real realm. */
public final class KeycloakHttpStub implements AutoCloseable {
  static final String GROUP =
      "{\"id\":\"admin-group-id\",\"name\":\"camunda-admin\",\"path\":\"/camunda-admin\"}";
  static final String USER =
      "{\"id\":\"user-id\",\"username\":\"alice\",\"email\":\"alice@example.test\","
          + "\"firstName\":\"Alice\",\"lastName\":\"Tester\",\"enabled\":true}";
  final List<Request> requests = new CopyOnWriteArrayList<>();
  final AtomicInteger tokenRequests = new AtomicInteger();
  final AtomicInteger unauthorizedResponses = new AtomicInteger();
  volatile int tokenStatus = 200;
  volatile int queryStatus = 200;
  volatile boolean missingGroup;
  volatile boolean malformedToken;
  volatile boolean refreshToken;
  volatile String refreshTokenValue = "refresh-token";
  volatile boolean rejectRefresh;
  volatile int expiresIn = 300;
  private final HttpServer server;

  /** Starts the local identity server on an ephemeral port. */
  public KeycloakHttpStub() throws IOException {
    server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
    server.createContext("/", this::respond);
    server.start();
  }

  String baseUrl() {
    return "http://127.0.0.1:" + server.getAddress().getPort();
  }

  KeycloakIdentityProviderPlugin plugin() {
    KeycloakIdentityProviderPlugin plugin = new KeycloakIdentityProviderPlugin();
    plugin.setKeycloakIssuerUrl(baseUrl() + "/realms/smoke");
    plugin.setKeycloakAdminUrl(baseUrl() + "/admin/realms/smoke");
    plugin.setClientId("smoke");
    plugin.setClientSecret("smoke-secret");
    plugin.setAdministratorGroupName("camunda-admin");
    return plugin;
  }

  private void respond(HttpExchange exchange) throws IOException {
    String path = exchange.getRequestURI().getPath();
    String body = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
    requests.add(
        new Request(
            exchange.getRequestMethod(),
            path,
            exchange.getRequestHeaders().getFirst("Authorization"),
            exchange.getRequestHeaders().getFirst("Content-Type"),
            body));
    int status = 200;
    String response = "{}";
    if (path.endsWith("/protocol/openid-connect/token")) {
      int sequence = tokenRequests.incrementAndGet();
      status = tokenStatus;
      response =
          malformedToken
              ? "not-json"
              : "{\"access_token\":\"token-"
                  + sequence
                  + "\",\"token_type\":\"Bearer\",\"expires_in\":"
                  + expiresIn
                  + (refreshToken ? ",\"refresh_token\":\"" + refreshTokenValue + "\"" : "")
                  + "}";
      if (rejectRefresh && body.contains("grant_type=refresh_token")) {
        status = 400;
      }
    } else if (unauthorizedResponses.getAndUpdate(value -> Math.max(0, value - 1)) > 0) {
      status = 401;
    } else if (!"Bearer token-"
        .concat(String.valueOf(tokenRequests.get()))
        .equals(exchange.getRequestHeaders().getFirst("Authorization"))) {
      status = 403;
    } else if (path.endsWith("/group-by-path/camunda-admin")) {
      status = missingGroup ? 404 : 200;
      response = GROUP;
    } else if (path.endsWith("/groups") || path.endsWith("/users/user-id/groups")) {
      status = queryStatus;
      response = missingGroup ? "[]" : "[" + GROUP + "]";
    } else if (path.endsWith("/users")) {
      status = queryStatus;
      response = "[" + USER + "]";
    } else {
      status = 404;
    }
    byte[] bytes = response.getBytes(StandardCharsets.UTF_8);
    exchange.getResponseHeaders().set("Content-Type", "application/json");
    exchange.sendResponseHeaders(status, bytes.length);
    try (var output = exchange.getResponseBody()) {
      output.write(bytes);
    } finally {
      exchange.close();
    }
  }

  @Override
  public void close() {
    server.stop(0);
  }

  record Request(
      String method, String path, String authorization, String contentType, String body) {
    Map<String, String> form() {
      Map<String, String> values = new LinkedHashMap<>();
      for (String pair : body.split("&")) {
        String[] parts = pair.split("=", 2);
        String key = URLDecoder.decode(parts[0], StandardCharsets.UTF_8);
        String value = URLDecoder.decode(parts.length == 2 ? parts[1] : "", StandardCharsets.UTF_8);
        if (values.put(key, value) != null) {
          throw new AssertionError("Duplicate form parameter: " + key);
        }
      }
      return values;
    }
  }
}
