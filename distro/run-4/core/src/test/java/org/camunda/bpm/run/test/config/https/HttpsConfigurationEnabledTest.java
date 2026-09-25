/*
 * Copyright Camunda Services GmbH and/or licensed to Camunda Services GmbH
 * under one or more contributor license agreements. See the NOTICE file
 * distributed with this work for additional information regarding copyright
 * ownership. Camunda licenses this file to you under the Apache License,
 * Version 2.0; you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

package org.camunda.bpm.run.test.config.https;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.InputStream;
import java.net.http.HttpClient;
import java.security.KeyStore;
import java.util.List;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManagerFactory;
import org.camunda.bpm.run.CamundaBpmRun;
import org.camunda.bpm.run.test.AbstractRestTest;
import org.junit.Before;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.ExpectedException;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.web.client.ResourceAccessException;

/** Verifies HTTPS startup and rejects plain HTTP connections. */
@SpringBootTest(
    classes = {CamundaBpmRun.class},
    webEnvironment = WebEnvironment.DEFINED_PORT)
@ActiveProfiles(
    profiles = {"test-https-enabled"},
    inheritProfiles = true)
public class HttpsConfigurationEnabledTest extends AbstractRestTest {

  @Rule public ExpectedException exceptionRule = ExpectedException.none();

  /** Configures HTTPS trust for this client without changing JVM defaults. */
  @Before
  public void init() throws Exception {
    // Trust only this fixture's certificate and configure the client explicitly.
    // Changing the JVM's default SSLContext after client creation is too late.
    KeyStore trustStore = KeyStore.getInstance("PKCS12");
    try (InputStream input = getClass().getResourceAsStream("/keystore.p12")) {
      trustStore.load(input, "camunda".toCharArray());
    }
    TrustManagerFactory trustManagers =
        TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
    trustManagers.init(trustStore);
    SSLContext sslContext = SSLContext.getInstance("TLS");
    sslContext.init(null, trustManagers.getTrustManagers(), null);
    HttpClient client = HttpClient.newBuilder().sslContext(sslContext).build();
    testRestTemplate.getRestTemplate().setRequestFactory(new JdkClientHttpRequestFactory(client));
  }

  @Test
  public void shouldConnectWithHttps() {
    // given
    String url = "https://localhost:" + localPort + CONTEXT_PATH + "/task";

    // when
    ResponseEntity<List> response =
        testRestTemplate.exchange(url, HttpMethod.GET, HttpEntity.EMPTY, List.class);

    // then
    assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
  }

  @Test
  public void shouldNotRedirect() {
    // given
    String url = "http://localhost:" + 8080 + CONTEXT_PATH + "/task";

    // then
    exceptionRule.expect(ResourceAccessException.class);
    exceptionRule.expectMessage(
        "I/O error on GET request for \"http://localhost:8080/engine-rest/task\":");

    // then
    ResponseEntity<String> response =
        testRestTemplate.exchange(url, HttpMethod.GET, HttpEntity.EMPTY, String.class);
  }
}
