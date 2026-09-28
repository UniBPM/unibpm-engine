package org.unibpm.verification;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.UUID;
import org.camunda.bpm.engine.ProcessEngine;
import org.camunda.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.camunda.bpm.engine.impl.identity.IdentityProviderException;
import org.camunda.bpm.extension.keycloak.KeycloakIdentityProviderFactory;
import org.camunda.bpm.extension.keycloak.plugin.KeycloakIdentityProviderPlugin;
import org.junit.Test;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.SpringBootConfiguration;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.context.annotation.ComponentScan;
import org.springframework.context.annotation.FilterType;
import org.springframework.context.annotation.Import;
import org.springframework.stereotype.Component;

/** Starts an actual Boot 4 engine; tokens and identity queries go over HTTP. */
public class KeycloakRuntimeSmokeTest {
  @SpringBootConfiguration
  @EnableAutoConfiguration(
      excludeName = {
        "org.camunda.bpm.spring.boot.starter.rest.CamundaBpmRestJerseyAutoConfiguration",
        "org.camunda.bpm.spring.boot.starter.webapp.CamundaBpmWebappAutoConfiguration"
      })
  static class Application {}

  @SpringBootConfiguration
  @Import(Application.class)
  @ComponentScan(
      useDefaultFilters = false,
      basePackageClasses = BoundPlugin.class,
      includeFilters =
          @ComponentScan.Filter(type = FilterType.ASSIGNABLE_TYPE, classes = BoundPlugin.class))
  static class BindingApplication {}

  /** Consumer-style plugin with configuration bound before engine creation. */
  @Component
  @ConfigurationProperties(prefix = "plugin.identity.keycloak")
  public static class BoundPlugin extends KeycloakIdentityProviderPlugin {}

  @Test
  public void componentBindsKeycloakPropertiesBeforeEngineStartup() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub();
        ConfigurableApplicationContext context =
            start(
                new SpringApplication(BindingApplication.class),
                "--plugin.identity.keycloak.keycloak-issuer-url="
                    + stub.baseUrl()
                    + "/realms/smoke",
                "--plugin.identity.keycloak.keycloak-admin-url="
                    + stub.baseUrl()
                    + "/admin/realms/smoke",
                "--plugin.identity.keycloak.client-id=bound-client",
                "--plugin.identity.keycloak.client-secret=bound-secret",
                "--plugin.identity.keycloak.administrator-group-name=camunda-admin",
                "--plugin.identity.keycloak.use-group-path-as-camunda-group-id=true",
                "--plugin.identity.keycloak.max-http-connections=7")) {
      BoundPlugin plugin = context.getBean(BoundPlugin.class);
      assertEquals("bound-client", plugin.getClientId());
      assertEquals(7, plugin.getMaxHttpConnections());
      ProcessEngineConfigurationImpl config =
          (ProcessEngineConfigurationImpl)
              context.getBean(ProcessEngine.class).getProcessEngineConfiguration();
      assertTrue(config.getAdminGroups().contains("camunda-admin"));
      assertEquals("bound-client", stub.requests.get(0).form().get("client_id"));
      assertEquals("bound-secret", stub.requests.get(0).form().get("client_secret"));
      assertEquals(1, stub.tokenRequests.get());
    }
  }

  @Test
  public void startupObtainsTokenResolvesAdminAndQueriesIdentities() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub();
        ConfigurableApplicationContext context = start(stub.plugin())) {
      ProcessEngine engine = context.getBean(ProcessEngine.class);
      ProcessEngineConfigurationImpl config =
          (ProcessEngineConfigurationImpl) engine.getProcessEngineConfiguration();
      assertTrue(
          config.getIdentityProviderSessionFactory() instanceof KeycloakIdentityProviderFactory);
      assertTrue(config.getAdminGroups().contains("admin-group-id"));
      assertTrue(
          engine
                  .getAuthorizationService()
                  .createAuthorizationQuery()
                  .groupIdIn("admin-group-id")
                  .count()
              > 0);
      assertEquals("user-id", engine.getIdentityService().createUserQuery().singleResult().getId());
      assertEquals(
          "Alice", engine.getIdentityService().createUserQuery().singleResult().getFirstName());
      assertEquals(
          "admin-group-id",
          engine
              .getIdentityService()
              .createGroupQuery()
              .groupMember("user-id")
              .singleResult()
              .getId());
      assertEquals(1, stub.tokenRequests.get());
      KeycloakHttpStub.Request token = stub.requests.get(0);
      assertEquals("POST", token.method());
      assertEquals("/realms/smoke/protocol/openid-connect/token", token.path());
      assertTrue(token.contentType().startsWith("application/x-www-form-urlencoded"));
      assertEquals(
          "client_id=smoke&client_secret=smoke-secret&grant_type=client_credentials", token.body());
      KeycloakHttpStub.Request group = stub.requests.get(1);
      assertEquals("GET", group.method());
      assertEquals("/admin/realms/smoke/group-by-path/camunda-admin", group.path());
      assertEquals("Bearer token-1", group.authorization());
    }
  }

  @Test
  public void groupPathMappingIsPreserved() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      KeycloakIdentityProviderPlugin plugin = stub.plugin();
      plugin.setUseGroupPathAsCamundaGroupId(true);
      try (ConfigurableApplicationContext context = start(plugin)) {
        ProcessEngineConfigurationImpl config =
            (ProcessEngineConfigurationImpl)
                context.getBean(ProcessEngine.class).getProcessEngineConfiguration();
        assertTrue(config.getAdminGroups().contains("camunda-admin"));
      }
    }
  }

  @Test
  public void invalidClientCredentialsPreventStartup() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.tokenStatus = 401;
      RuntimeException failure = assertThrows(RuntimeException.class, () -> start(stub.plugin()));
      assertIdentityFailure(failure);
      assertTrue(stub.requests.stream().allMatch(request -> request.path().endsWith("/token")));
    }
  }

  @Test
  public void missingAdministratorGroupPreventsStartup() throws Exception {
    try (KeycloakHttpStub stub = new KeycloakHttpStub()) {
      stub.missingGroup = true;
      assertIdentityFailure(assertThrows(RuntimeException.class, () -> start(stub.plugin())));
    }
  }

  private static void assertIdentityFailure(Throwable failure) {
    while (failure != null && !(failure instanceof IdentityProviderException)) {
      failure = failure.getCause();
    }
    assertNotNull(
        "Expected a Keycloak identity failure, not a linkage or Spring wiring error", failure);
  }

  private ConfigurableApplicationContext start(KeycloakIdentityProviderPlugin plugin) {
    SpringApplication application = new SpringApplication(Application.class);
    application.addInitializers(
        context ->
            context.getBeanFactory().registerSingleton("keycloakIdentityProviderPlugin", plugin));
    return start(application);
  }

  private ConfigurableApplicationContext start(
      SpringApplication application, String... properties) {
    application.setWebApplicationType(WebApplicationType.NONE);
    var arguments =
        new ArrayList<>(
            Arrays.asList(
                "--spring.main.banner-mode=off",
                "--spring.datasource.url=jdbc:h2:mem:" + UUID.randomUUID(),
                "--spring.datasource.username=sa",
                "--spring.datasource.password=",
                "--camunda.bpm.process-engine-name=keycloakVerification",
                "--camunda.bpm.database.schema-update=true",
                "--camunda.bpm.authorization.enabled=true",
                "--camunda.bpm.job-execution.enabled=false",
                "--camunda.bpm.metrics.enabled=false",
                "--camunda.bpm.generic-properties.properties.enforce-history-time-to-live=false"));
    arguments.addAll(Arrays.asList(properties));
    return application.run(arguments.toArray(String[]::new));
  }
}
