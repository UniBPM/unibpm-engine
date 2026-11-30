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

import java.util.Map;
import org.camunda.bpm.engine.ProcessEngine;
import org.camunda.bpm.engine.ProcessEngineConfiguration;
import org.junit.Test;

/** Exercises an existing DMN model through the public embedded engine. */
public class EmbeddedEngineSmokeTest {

  @Test
  public void evaluatesExistingDecisionWithoutSpring() {
    ProcessEngine engine =
        ProcessEngineConfiguration.createStandaloneInMemProcessEngineConfiguration()
            .buildProcessEngine();
    try {
      engine
          .getRepositoryService()
          .createDeployment()
          .addClasspathResource("simpleDecisionTable.dmn")
          .deploy();
      String result =
          engine
              .getDecisionService()
              .evaluateDecisionTableByKey("decision", Map.of("status", "gold"))
              .getSingleResult()
              .getSingleEntry();
      assertEquals("A", result);
    } finally {
      engine.close();
    }
  }
}
