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

import java.util.Map;
import java.util.Properties;
import org.camunda.bpm.engine.ProcessEngine;
import org.camunda.bpm.engine.ProcessEngineConfiguration;
import org.camunda.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.camunda.bpm.model.bpmn.Bpmn;
import org.camunda.spin.plugin.impl.SpinProcessEnginePlugin;
import org.camunda.spin.plugin.variable.SpinValues;

/** Writes the pre-upgrade state in a JVM using the original Camunda artifacts. */
class MigrationSeed {
  public static void main(String[] args) throws Exception {
    assertBaselineVersion();
    var configuration =
        (ProcessEngineConfigurationImpl)
            ProcessEngineConfiguration.createStandaloneProcessEngineConfiguration()
                .setJdbcUrl(args[0])
                .setJdbcDriver("org.postgresql.Driver")
                .setJdbcUsername(System.getenv("PGUSER"))
                .setJdbcPassword(System.getenv().getOrDefault("PGPASSWORD", ""))
                .setHistory("full")
                .setJobExecutorActivate(false)
                .setDatabaseSchemaUpdate("true");
    configuration.getProcessEnginePlugins().add(new SpinProcessEnginePlugin());
    ProcessEngine engine = configuration.buildProcessEngine();
    try {
      var process =
          Bpmn.createExecutableProcess("unibpmPostgresqlUpgrade")
              .camundaHistoryTimeToLive(1)
              .startEvent()
              .userTask("review")
              .name("Review before engine upgrade")
              .endEvent()
              .done();
      engine
          .getRepositoryService()
          .createDeployment()
          .addModelInstance("upgrade.bpmn", process)
          .deploy();
      var order = SpinValues.jsonValue("{\"reference\":\"original\",\"quantity\":42}").create();
      var instance =
          engine.getRuntimeService().startProcessInstanceByKey(
              "unibpmPostgresqlUpgrade", Map.of("order", order));
      long taskCount =
          engine.getTaskService().createTaskQuery().processInstanceId(instance.getId()).count();
      if (taskCount != 1) {
        throw new AssertionError("Camunda 7.24.0 did not persist the pending task");
      }
      System.out.println("PASS: Camunda 7.24.0 persisted a pending task with a Spin JSON variable");
    } finally {
      engine.close();
    }
  }

  private static void assertBaselineVersion() throws Exception {
    try (var metadata = ProcessEngine.class.getResourceAsStream(
        "/META-INF/maven/org.camunda.bpm/camunda-engine/pom.properties")) {
      if (metadata == null) {
        throw new AssertionError("Camunda JVM classpath has no engine Maven metadata");
      }
      var properties = new Properties();
      properties.load(metadata);
      if (!"7.24.0".equals(properties.getProperty("version"))) {
        throw new AssertionError("Camunda JVM must use engine 7.24.0");
      }
    }
  }
}
