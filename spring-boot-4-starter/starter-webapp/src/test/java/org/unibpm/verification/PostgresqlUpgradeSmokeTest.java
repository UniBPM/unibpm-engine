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

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assume.assumeNotNull;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.Properties;
import org.camunda.bpm.engine.ProcessEngine;
import org.camunda.spin.plugin.variable.value.JsonValue;
import org.junit.Test;
import org.springframework.boot.SpringApplication;
import org.springframework.context.ConfigurableApplicationContext;

/** Opens a copy of the database seeded by the original Camunda 7.24.0 JVM. */
public class PostgresqlUpgradeSmokeTest {

  @Test
  public void completesTheExistingInstanceAndKeepsItsHistory() throws Exception {
    String url = System.getProperty("verification.upgrade.jdbc.url");
    assumeNotNull(url);
    Path fixture = Path.of(System.getProperty("verification.upgrade.fixture"));
    Path seedFile = Path.of(System.getProperty("verification.upgrade.seed"));
    var seed = new Properties();
    try (var input = Files.newInputStream(seedFile)) {
      seed.load(input);
    }
    Class<?> delegate = Class.forName("org.unibpm.verification.LegacyUpgradeDelegate");
    assertEquals(
        Path.of(System.getProperty("verification.upgrade.delegate.jar")).toRealPath(),
        Path.of(delegate.getProtectionDomain().getCodeSource().getLocation().toURI()).toRealPath());
    try (ConfigurableApplicationContext context =
        SpringApplication.run(
            BootRuntimeSmokeTest.Application.class,
            "--server.address=127.0.0.1",
            "--server.port=0",
            "--spring.datasource.url=" + url,
            "--spring.datasource.username=" + System.getenv("PGUSER"),
            "--spring.datasource.password=" + System.getenv().getOrDefault("PGPASSWORD", ""),
            "--camunda.bpm.history-level=full",
            "--camunda.bpm.auto-deployment-enabled=false",
            "--camunda.bpm.database.schema-update=false",
            "--camunda.bpm.job-execution.enabled=false",
            "--camunda.bpm.metrics.enabled=false",
            "--camunda.bpm.metrics.db-reporter-activate=false")) {
      ProcessEngine engine = context.getBean(ProcessEngine.class);
      assertEquals("false", engine.getProcessEngineConfiguration().getDatabaseSchemaUpdate());
      var instance =
          engine.getRuntimeService().createProcessInstanceQuery()
              .processDefinitionKey("unibpmPostgresqlUpgrade")
              .singleResult();
      assertNotNull("The instance created by Camunda 7.24.0 is missing", instance);
      String id = instance.getId();
      assertEquals(seed.getProperty("instance"), id);
      assertEquals(seed.getProperty("definition"), instance.getProcessDefinitionId());
      var repository = engine.getRepositoryService();
      var definition = repository.getProcessDefinition(instance.getProcessDefinitionId());
      String deploymentId = definition.getDeploymentId();
      assertEquals(seed.getProperty("deployment"), deploymentId);
      var decision = repository.createDecisionDefinitionQuery().deploymentId(deploymentId)
          .decisionDefinitionKey("upgradeDecision").singleResult();
      assertNotNull("The pre-upgrade DMN definition is missing", decision);
      assertEquals(seed.getProperty("decision"), decision.getId());
      for (String resource : List.of("upgrade.bpmn", "upgrade.dmn")) {
        try (var deployed = repository.getResourceAsStream(deploymentId, resource)) {
          assertArrayEquals(
              resource,
              Files.readAllBytes(fixture.resolve(resource)),
              deployed.readAllBytes());
        }
      }
      var task = engine.getTaskService().createTaskQuery().processInstanceId(id).singleResult();
      assertNotNull("The pre-upgrade user task is missing", task);
      assertEquals(seed.getProperty("task"), task.getId());
      assertEquals("review", task.getTaskDefinitionKey());
      assertOrder(engine.getRuntimeService().getVariableTyped(id, "order"));
      assertEquals(
          1L,
          engine.getHistoryService().createHistoricProcessInstanceQuery()
              .processInstanceId(id)
              .unfinished()
              .count());

      String base = "http://127.0.0.1:" + context.getEnvironment().getProperty("local.server.port");
      URI completeTask = URI.create(base + "/engine-rest/task/" + task.getId() + "/complete");
      var response =
          HttpClient.newHttpClient()
              .send(
                  HttpRequest.newBuilder(completeTask)
                      .timeout(Duration.ofSeconds(10))
                      .header("Content-Type", "application/json")
                      .POST(HttpRequest.BodyPublishers.ofString("{}"))
                      .build(),
                  HttpResponse.BodyHandlers.ofString());
      assertEquals(response.body(), 204, response.statusCode());
      assertEquals(
          0L,
          engine.getRuntimeService().createProcessInstanceQuery().processInstanceId(id).count());
      assertEquals(
          1L,
          engine.getHistoryService().createHistoricProcessInstanceQuery()
              .processInstanceId(id)
              .finished()
              .count());
      assertEquals(
          1L, engine.getHistoryService().createHistoricTaskInstanceQuery()
              .taskId(task.getId()).finished().count());
      assertEquals(
          1L, engine.getHistoryService().createHistoricDecisionInstanceQuery()
              .decisionDefinitionId(decision.getId()).processInstanceId(id).count());
      var result = engine.getHistoryService().createHistoricVariableInstanceQuery()
          .processInstanceId(id).variableName("delegateResult").singleResult();
      assertNotNull("The legacy JavaDelegate did not persist its result", result);
      assertEquals("legacy:A", result.getValue());
      var order =
          engine.getHistoryService().createHistoricVariableInstanceQuery()
              .processInstanceId(id)
              .variableName("order")
              .singleResult();
      assertNotNull("The original variable history is missing", order);
      assertOrder((JsonValue) order.getTypedValue());
    }
  }

  private static void assertOrder(JsonValue order) {
    assertNotNull("The Spin JSON variable is missing", order);
    assertEquals("original", order.getValue().prop("reference").stringValue());
    assertEquals(42, order.getValue().prop("quantity").numberValue().intValue());
  }
}
