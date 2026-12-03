/*
 * Copyright UniBPM contributors.
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

package org.unibpm.verification;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import java.net.CookieManager;
import java.net.CookiePolicy;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import org.camunda.bpm.engine.ProcessEngine;
import org.camunda.bpm.model.bpmn.Bpmn;
import org.camunda.spin.plugin.variable.SpinValues;
import org.camunda.spin.plugin.variable.value.JsonValue;
import org.junit.Test;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.SpringBootConfiguration;
import org.springframework.boot.SpringBootVersion;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.core.SpringVersion;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

/** Exercises an application against the published Boot 4 starter. */
public class BootRuntimeSmokeTest {

  @SpringBootConfiguration
  @EnableAutoConfiguration
  static class Application {}

  @Test
  public void publishedRuntimeWorks() throws Exception {
    assertTrue(SpringBootVersion.getVersion().startsWith("4."));
    assertTrue(SpringVersion.getVersion().startsWith("7."));
    var jaxbProviders = getClass().getClassLoader()
        .getResources("META-INF/services/jakarta.xml.bind.JAXBContextFactory");
    assertEquals(1, Collections.list(jaxbProviders).size());
    SpringApplication application = new SpringApplication(Application.class);
    Map<String, Object> properties = new HashMap<>();
    properties.put("server.address", "127.0.0.1");
    properties.put("server.port", "0");
    properties.put(
        "spring.datasource.url",
        System.getProperty("verification.jdbc.url", "jdbc:h2:mem:" + UUID.randomUUID()));
    properties.put(
        "spring.datasource.username", System.getProperty("verification.jdbc.user", "sa"));
    properties.put(
        "spring.datasource.password", System.getProperty("verification.jdbc.password", ""));
    properties.put("camunda.bpm.process-engine-name", "default");
    properties.put("camunda.bpm.database.schema-update", "true");
    properties.put("camunda.bpm.history-level", "full");
    properties.put("camunda.bpm.job-execution.enabled", "true");
    properties.put("camunda.bpm.job-execution.wait-time-in-millis", "100");
    properties.put("camunda.bpm.metrics.enabled", "false");
    properties.put("camunda.bpm.metrics.db-reporter-activate", "false");
    properties.put(
        "camunda.bpm.generic-properties.properties.enforce-history-time-to-live", "false");
    properties.put("camunda.bpm.admin-user.id", "verification");
    properties.put("camunda.bpm.admin-user.password", "verification-only");
    properties.put("management.endpoints.web.exposure.include", "health");
    // Command-line properties deliberately override any module test application.properties.
    String[] arguments =
        properties.entrySet().stream()
            .map(entry -> "--" + entry.getKey() + "=" + entry.getValue())
            .toArray(String[]::new);
    try (ConfigurableApplicationContext context = application.run(arguments)) {
      ProcessEngine engine = context.getBean(ProcessEngine.class);
      engine
          .getRepositoryService()
          .createDeployment()
          .addModelInstance(
              "verification.bpmn",
              Bpmn.createExecutableProcess("verification")
                  .startEvent()
                  .userTask("work")
                  .endEvent()
                  .done())
          .deploy();
      var instance =
          engine
              .getRuntimeService()
              .startProcessInstanceByKey(
                  "verification",
                  Map.of("payload", SpinValues.jsonValue("{\"answer\":42}").create()));
      JsonValue value = engine.getRuntimeService().getVariableTyped(instance.getId(), "payload");
      assertEquals(42, value.getValue().prop("answer").numberValue().intValue());

      PlatformTransactionManager manager = context.getBean(PlatformTransactionManager.class);
      TransactionTemplate outer = new TransactionTemplate(manager);
      TransactionTemplate inner = new TransactionTemplate(manager);
      inner.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
      outer.executeWithoutResult(
          status -> {
            engine.getRuntimeService().startProcessInstanceByKey("verification", "rolled-back");
            inner.executeWithoutResult(
                nested ->
                    engine
                        .getRuntimeService()
                        .startProcessInstanceByKey("verification", "committed"));
            status.setRollbackOnly();
          });
      assertEquals(
          0,
          engine
              .getRuntimeService()
              .createProcessInstanceQuery()
              .processInstanceBusinessKey("rolled-back")
              .count());
      assertEquals(
          1,
          engine
              .getRuntimeService()
              .createProcessInstanceQuery()
              .processInstanceBusinessKey("committed")
              .count());
      engine
          .getTaskService()
          .complete(
              engine
                  .getTaskService()
                  .createTaskQuery()
                  .processInstanceId(instance.getId())
                  .singleResult()
                  .getId());
      assertEquals(
          1,
          engine
              .getHistoryService()
              .createHistoricProcessInstanceQuery()
              .processInstanceId(instance.getId())
              .finished()
              .count());

      engine
          .getRepositoryService()
          .createDeployment()
          .addModelInstance(
              "async.bpmn",
              Bpmn.createExecutableProcess("asyncVerification")
                  .startEvent()
                  .userTask("asyncWork")
                  .camundaAsyncBefore()
                  .endEvent()
                  .done())
          .deploy();
      var async = engine.getRuntimeService().startProcessInstanceByKey("asyncVerification");
      long deadline = System.nanoTime() + Duration.ofSeconds(20).toNanos();
      while (engine.getTaskService().createTaskQuery().processInstanceId(async.getId()).count() == 0
          && System.nanoTime() < deadline) {
        Thread.sleep(50);
      }
      assertNotNull(
          engine
              .getTaskService()
              .createTaskQuery()
              .processInstanceId(async.getId())
              .singleResult());
      assertEquals(0, engine.getRuntimeService().createIncidentQuery().count());

      String base = "http://127.0.0.1:" + context.getEnvironment().getProperty("local.server.port");
      CookieManager cookies = new CookieManager(null, CookiePolicy.ACCEPT_ALL);
      HttpClient client =
          HttpClient.newBuilder()
              .connectTimeout(Duration.ofSeconds(5))
              .cookieHandler(cookies)
              .followRedirects(HttpClient.Redirect.NORMAL)
              .build();
      assertTrue(get(client, base + "/engine-rest/engine").body().contains("default"));
      assertTrue(get(client, base + "/engine-rest/version").body().contains("7.25.3"));
      assertTrue(get(client, base + "/actuator/health").body().contains("UP"));
      for (String app : new String[] {"admin", "cockpit", "tasklist"}) {
        var page = get(client, base + "/camunda/app/" + app + "/default/");
        assertTrue(page.body().toLowerCase().contains("<html"));
        assertFalse("Unexpected setup redirect", page.uri().getPath().contains("/setup/"));
      }
      get(client, base + "/camunda/app/welcome/default/");
      String xsrf =
          cookies.getCookieStore().getCookies().stream()
              .filter(cookie -> "XSRF-TOKEN".equals(cookie.getName()))
              .findFirst()
              .orElseThrow()
              .getValue();
      var login =
          client.send(
              HttpRequest.newBuilder(
                      URI.create(base + "/camunda/api/admin/auth/user/default/login/welcome"))
                  .timeout(Duration.ofSeconds(10))
                  .header("X-XSRF-TOKEN", xsrf)
                  .header("Content-Type", "application/x-www-form-urlencoded")
                  .POST(
                      HttpRequest.BodyPublishers.ofString(
                          "username=verification&password=verification-only"))
                  .build(),
              HttpResponse.BodyHandlers.ofString());
      assertEquals(login.body(), 200, login.statusCode());
      assertTrue(
          get(client, base + "/camunda/api/admin/auth/user/default")
              .body()
              .contains("verification"));
    }
  }

  private static HttpResponse<String> get(HttpClient client, String uri) throws Exception {
    var response =
        client.send(
            HttpRequest.newBuilder(URI.create(uri)).timeout(Duration.ofSeconds(10)).GET().build(),
            HttpResponse.BodyHandlers.ofString());
    assertEquals(uri + " " + response.body(), 200, response.statusCode());
    return response;
  }
}
