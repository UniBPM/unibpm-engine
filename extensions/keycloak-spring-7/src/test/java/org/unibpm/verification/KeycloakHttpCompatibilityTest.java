package org.unibpm.verification;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import java.util.List;
import java.util.Map;
import org.camunda.bpm.engine.impl.identity.IdentityProviderException;
import org.camunda.bpm.extension.keycloak.CacheableKeycloakGroupQuery;
import org.camunda.bpm.extension.keycloak.CacheableKeycloakUserQuery;
import org.camunda.bpm.extension.keycloak.KeycloakConfiguration;
import org.camunda.bpm.extension.keycloak.KeycloakContextProvider;
import org.camunda.bpm.extension.keycloak.KeycloakGroupQuery;
import org.camunda.bpm.extension.keycloak.KeycloakGroupService;
import org.camunda.bpm.extension.keycloak.KeycloakIdentityProviderFactory;
import org.camunda.bpm.extension.keycloak.KeycloakIdentityProviderSession;
import org.camunda.bpm.extension.keycloak.KeycloakServiceBase;
import org.camunda.bpm.extension.keycloak.KeycloakUserQuery;
import org.camunda.bpm.extension.keycloak.KeycloakUserService;
import org.camunda.bpm.extension.keycloak.rest.KeycloakRestTemplate;
import org.junit.Test;
import org.springframework.http.HttpMethod;
import org.springframework.web.client.HttpClientErrorException;

/** Exercises Spring 7 request constructors and response/error APIs over a real socket. */
public class KeycloakHttpCompatibilityTest {
  @Test
  public void userMappingRetriesUriRequestsForEmailAndUsername() throws Exception {
    for (boolean email : new boolean[] {true, false}) {
      try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
        var plugin = stub.plugin();
        plugin.setUseEmailAsCamundaUserId(email);
        plugin.setUseUsernameAsCamundaUserId(!email);
        KeycloakRestTemplate template = new KeycloakRestTemplate();
        KeycloakContextProvider provider = new KeycloakContextProvider(plugin, template);
        stub.unauthorizedResponses.set(1);
        assertEquals(
            "user-id",
            new UserMapping(plugin, template, provider)
                .resolve(email ? "alice@example.test" : "alice"));
        assertEquals(2, stub.tokenRequests.get());
        assertEquals(4, stub.requests.size());
        assertEquals("Bearer token-2", stub.requests.get(3).authorization());
      }
    }
  }

  @Test
  public void persistentUnauthorizedUserMappingIsRetriedOnlyOnce() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      var plugin = stub.plugin();
      plugin.setUseUsernameAsCamundaUserId(true);
      KeycloakRestTemplate template = new KeycloakRestTemplate();
      KeycloakContextProvider provider = new KeycloakContextProvider(plugin, template);
      stub.unauthorizedResponses.set(3);
      assertThrows(
          HttpClientErrorException.Unauthorized.class,
          () -> new UserMapping(plugin, template, provider).resolve("alice"));
      assertEquals(2, stub.tokenRequests.get());
      assertEquals(4, stub.requests.size());
    }
  }

  @Test
  public void tokenAndRefreshFormsPreserveReservedAndUnicodeCharacters() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      var plugin = stub.plugin();
      plugin.setClientId("client+ &=/% клиент");
      plugin.setClientSecret("secret+&grant_type=password=/% пароль");
      stub.refreshToken = true;
      stub.refreshTokenValue = "refresh+ &=/% токен";
      stub.expiresIn = 0;
      KeycloakContextProvider provider =
          new KeycloakContextProvider(plugin, new KeycloakRestTemplate());
      provider.createApiRequestEntity();
      provider.createApiRequestEntity();
      assertEquals(
          Map.of(
              "client_id",
              plugin.getClientId(),
              "client_secret",
              plugin.getClientSecret(),
              "grant_type",
              "client_credentials"),
          stub.requests.get(0).form());
      assertEquals(
          Map.of(
              "client_id",
              plugin.getClientId(),
              "client_secret",
              plugin.getClientSecret(),
              "refresh_token",
              stub.refreshTokenValue,
              "grant_type",
              "refresh_token"),
          stub.requests.get(1).form());
    }
  }

  @Test
  public void passwordFormPreservesEveryFieldAndRejectsEmptyPassword() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      var plugin = stub.plugin();
      plugin.setUseUsernameAsCamundaUserId(true);
      plugin.setClientId("client+ &=/%");
      plugin.setClientSecret("secret+ &=/%");
      var session =
          (KeycloakIdentityProviderSession)
              new KeycloakIdentityProviderFactory(plugin, List.of()).openSession();
      String username = "alice+&=/% имя";
      String password = "password+&grant_type=client_credentials=/% пароль";
      assertTrue(session.checkPassword(username, password));
      assertEquals(
          Map.of(
              "client_id",
              plugin.getClientId(),
              "client_secret",
              plugin.getClientSecret(),
              "username",
              username,
              "password",
              password,
              "grant_type",
              "password"),
          stub.requests.get(0).form());
      assertEquals(false, session.checkPassword(username, ""));
      assertEquals(1, stub.requests.size());
    }
  }

  private static class UserMapping extends KeycloakServiceBase {
    UserMapping(
        KeycloakConfiguration config,
        KeycloakRestTemplate template,
        KeycloakContextProvider provider) {
      super(config, template, provider);
    }

    String resolve(String userId)
        throws org.camunda.bpm.extension.keycloak.KeycloakUserNotFoundException {
      return getKeycloakUserID(userId);
    }
  }

  @Test
  public void tokenWithoutRefreshTokenIsRenewedWhenExpired() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.expiresIn = 0;
      KeycloakContextProvider provider =
          new KeycloakContextProvider(stub.plugin(), new KeycloakRestTemplate());
      assertEquals(
          "Bearer token-1",
          provider.createApiRequestEntity().getHeaders().getFirst("Authorization"));
      assertEquals(
          "Bearer token-2",
          provider.createApiRequestEntity().getHeaders().getFirst("Authorization"));
      assertEquals(2, stub.tokenRequests.get());
      assertTrue(
          stub.requests.stream()
              .allMatch(request -> request.body().contains("grant_type=client_credentials")));
    }
  }

  @Test
  public void expiredTokenIsRefreshed() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.expiresIn = 0;
      stub.refreshToken = true;
      KeycloakContextProvider provider =
          new KeycloakContextProvider(stub.plugin(), new KeycloakRestTemplate());
      provider.createApiRequestEntity();
      assertEquals(
          "Bearer token-2",
          provider.createApiRequestEntity().getHeaders().getFirst("Authorization"));
      assertEquals(
          "client_id=smoke&client_secret=smoke-secret"
              + "&refresh_token=refresh-token&grant_type=refresh_token",
          stub.requests.get(1).body());
    }
  }

  @Test
  public void rejectedRefreshFallsBackToClientCredentials() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.expiresIn = 0;
      stub.refreshToken = true;
      stub.rejectRefresh = true;
      KeycloakContextProvider provider =
          new KeycloakContextProvider(stub.plugin(), new KeycloakRestTemplate());
      provider.createApiRequestEntity();
      assertEquals(
          "Bearer token-3",
          provider.createApiRequestEntity().getHeaders().getFirst("Authorization"));
      assertEquals(3, stub.tokenRequests.get());
      assertTrue(stub.requests.get(2).body().contains("grant_type=client_credentials"));
    }
  }

  @Test
  public void unauthorizedQueryRetriesOnceWithNewToken() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.unauthorizedResponses.set(1);
      KeycloakRestTemplate template = new KeycloakRestTemplate();
      new KeycloakContextProvider(stub.plugin(), template);
      assertEquals(
          200,
          template
              .exchange(stub.baseUrl() + "/admin/realms/smoke/groups", HttpMethod.GET, String.class)
              .getStatusCode()
              .value());
      assertEquals(2, stub.tokenRequests.get());
      assertEquals("Bearer token-2", stub.requests.get(3).authorization());
    }
  }

  @Test
  public void persistentUnauthorizedDoesNotRetryIndefinitely() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.unauthorizedResponses.set(3);
      KeycloakRestTemplate template = new KeycloakRestTemplate();
      new KeycloakContextProvider(stub.plugin(), template);
      assertThrows(
          HttpClientErrorException.Unauthorized.class,
          () ->
              template.exchange(
                  stub.baseUrl() + "/admin/realms/smoke/groups", HttpMethod.GET, String.class));
      assertEquals(2, stub.tokenRequests.get());
      assertEquals(4, stub.requests.size());
    }
  }

  @Test
  public void malformedTokenFailsClosed() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.malformedToken = true;
      KeycloakContextProvider provider =
          new KeycloakContextProvider(stub.plugin(), new KeycloakRestTemplate());
      assertThrows(IdentityProviderException.class, provider::createApiRequestEntity);
      assertEquals(1, stub.requests.size());
    }
  }

  @Test
  public void unexpectedSuccessfulTokenStatusUsesSpring7StatusApi() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.tokenStatus = 201;
      KeycloakContextProvider provider =
          new KeycloakContextProvider(stub.plugin(), new KeycloakRestTemplate());
      IdentityProviderException failure =
          assertThrows(IdentityProviderException.class, provider::createApiRequestEntity);
      assertTrue(failure.getMessage().contains("HTTP status code 201"));
    }
  }

  @Test
  public void unexpectedSuccessfulQueryStatusUsesSpring7StatusApi() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.queryStatus = 202;
      KeycloakRestTemplate template = new KeycloakRestTemplate();
      KeycloakContextProvider provider = new KeycloakContextProvider(stub.plugin(), template);
      KeycloakGroupService groups = new KeycloakGroupService(stub.plugin(), template, provider);
      KeycloakUserService users = new KeycloakUserService(stub.plugin(), template, provider);
      IdentityProviderException groupFailure =
          assertThrows(
              IdentityProviderException.class,
              () ->
                  groups.requestGroupsWithoutUserId(
                      CacheableKeycloakGroupQuery.of(new KeycloakGroupQuery())));
      IdentityProviderException userFailure =
          assertThrows(
              IdentityProviderException.class,
              () ->
                  users.requestUsersWithoutGroupId(
                      CacheableKeycloakUserQuery.of(new KeycloakUserQuery())));
      assertTrue(groupFailure.getMessage().contains("HTTP status code 202"));
      assertTrue(userFailure.getMessage().contains("HTTP status code 202"));
    }
  }
}
