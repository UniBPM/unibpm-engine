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

import java.util.UUID;
import org.camunda.bpm.engine.ProcessEngine;
import org.camunda.bpm.model.bpmn.Bpmn;
import org.junit.Test;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.SpringBootConfiguration;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.util.ClassUtils;

/** Checks JDBC engine startup, including a consumer without optional integrations. */
public class CoreRuntimeSmokeTest {

  @SpringBootConfiguration
  // The module test classpath also contains REST and Webapps; the core consumer does not.
  @EnableAutoConfiguration(excludeName = {
    "org.camunda.bpm.spring.boot.starter.rest.CamundaBpmRestJerseyAutoConfiguration",
    "org.camunda.bpm.spring.boot.starter.webapp.CamundaBpmWebappAutoConfiguration"
  })
  static class Application {}

  @Test
  public void engineRunsWithJdbcOnly() {
    if (Boolean.getBoolean("verification.core.only")) {
      for (String optional :
          new String[] {
            "jakarta.servlet.Servlet",
            "jakarta.persistence.EntityManager",
            "org.springframework.boot.actuate.health.HealthIndicator",
            "org.springframework.boot.health.contributor.HealthIndicator",
            "org.camunda.spin.Spin"
          }) {
        assertFalse(optional, ClassUtils.isPresent(optional, getClass().getClassLoader()));
      }
    }
    SpringApplication application = new SpringApplication(Application.class);
    application.setWebApplicationType(WebApplicationType.NONE);
    try (ConfigurableApplicationContext context =
        application.run(
            "--spring.datasource.url=jdbc:h2:mem:" + UUID.randomUUID(),
            "--spring.datasource.username=sa",
            "--spring.datasource.password=",
            "--camunda.bpm.process-engine-name=coreVerification",
            "--camunda.bpm.database.schema-update=true",
            "--camunda.bpm.history-level=full",
            "--camunda.bpm.job-execution.enabled=false",
            "--camunda.bpm.metrics.enabled=false",
            "--camunda.bpm.generic-properties.properties.enforce-history-time-to-live=false")) {
      ProcessEngine engine = context.getBean(ProcessEngine.class);
      assertEquals("coreVerification", engine.getName());
      engine
          .getRepositoryService()
          .createDeployment()
          .addModelInstance(
              "core.bpmn",
              Bpmn.createExecutableProcess("coreVerification").startEvent().endEvent().done())
          .deploy();
      engine.getRuntimeService().startProcessInstanceByKey("coreVerification");
      assertEquals(
          1, engine.getHistoryService().createHistoricProcessInstanceQuery().finished().count());
    }
  }
}
