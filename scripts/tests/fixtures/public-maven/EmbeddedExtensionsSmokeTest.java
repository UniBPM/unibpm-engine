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

import static org.junit.jupiter.api.Assertions.assertTrue;

import org.camunda.bpm.engine.ProcessEngine;
import org.camunda.bpm.extension.keycloak.KeycloakIdentityProviderFactory;
import org.camunda.bpm.extension.keycloak.plugin.KeycloakIdentityProviderPlugin;
import org.camunda.community.process_test_coverage.engine.platform7.ElementCoverageParseListener;
import org.camunda.community.process_test_coverage.engine.platform7.ProcessCoverageInMemProcessEngineConfiguration;
import org.junit.jupiter.api.Test;

/** Starts the embedded engine with representative community extensions. */
public class EmbeddedExtensionsSmokeTest {

  @Test
  public void initializesCommunityExtensionsOnUniBpm() {
    var keycloak = new KeycloakIdentityProviderPlugin();
    keycloak.setKeycloakIssuerUrl("https://keycloak.example.invalid/realms/test");
    keycloak.setKeycloakAdminUrl("https://keycloak.example.invalid/admin/realms/test");
    keycloak.setClientId("smoke-test");
    keycloak.setClientSecret("synthetic-secret");
    var configuration = new ProcessCoverageInMemProcessEngineConfiguration();
    configuration.getProcessEnginePlugins().add(keycloak);

    ProcessEngine engine = configuration.buildProcessEngine();
    try {
      var identityFactory = configuration.getIdentityProviderSessionFactory();
      assertTrue(identityFactory instanceof KeycloakIdentityProviderFactory);
      assertTrue(configuration.getCustomPostBPMNParseListeners().stream()
          .anyMatch(ElementCoverageParseListener.class::isInstance));
    } finally {
      engine.close();
    }
  }
}
