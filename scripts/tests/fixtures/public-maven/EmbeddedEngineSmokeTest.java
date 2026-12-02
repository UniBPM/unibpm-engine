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

import static org.camunda.spin.plugin.variable.SpinValues.xmlValue;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import org.camunda.bpm.engine.ProcessEngine;
import org.camunda.bpm.engine.ProcessEngineConfiguration;
import org.camunda.bpm.engine.impl.cfg.ProcessEngineConfigurationImpl;
import org.camunda.bpm.model.bpmn.Bpmn;
import org.camunda.connect.Connectors;
import org.camunda.connect.httpclient.HttpConnector;
import org.camunda.connect.httpclient.HttpResponse;
import org.camunda.connect.httpclient.soap.SoapHttpConnector;
import org.camunda.connect.plugin.impl.ConnectProcessEnginePlugin;
import org.camunda.spin.DataFormats;
import org.camunda.spin.plugin.impl.SpinProcessEnginePlugin;
import org.camunda.spin.plugin.variable.value.XmlValue;
import org.junit.Test;

/** Exercises DMN, Spin XML and Connect through the public embedded engine. */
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

  @Test
  public void persistsSpinXmlProcessVariable() {
    var configuration = (ProcessEngineConfigurationImpl)
        ProcessEngineConfiguration.createStandaloneInMemProcessEngineConfiguration();
    configuration.getProcessEnginePlugins().add(new SpinProcessEnginePlugin());
    ProcessEngine engine = configuration.buildProcessEngine();
    try {
      var process = Bpmn.createExecutableProcess("xmlVariable")
          .camundaHistoryTimeToLive(1).startEvent().userTask("wait").endEvent().done();
      engine.getRepositoryService().createDeployment()
          .addModelInstance("xmlVariable.bpmn", process).deploy();
      String xml = "<order><id>42</id></order>";
      var runtime = engine.getRuntimeService();
      String instance = runtime.startProcessInstanceByKey(
          "xmlVariable", Map.of("order", xmlValue(xml).create())).getId();

      XmlValue serialized = runtime.getVariableTyped(instance, "order", false);
      assertFalse(serialized.isDeserialized());
      assertEquals(DataFormats.XML_DATAFORMAT_NAME, serialized.getSerializationDataFormat());
      assertEquals(xml, serialized.getValueSerialized());
      XmlValue restored = runtime.getVariableTyped(instance, "order");
      assertEquals("42", restored.getValue().childElement("id").textContent());
    } finally {
      engine.close();
    }
  }

  @Test(timeout = 30000)
  public void callsLocalHttpAndSoapServices() throws IOException {
    var configuration = (ProcessEngineConfigurationImpl)
        ProcessEngineConfiguration.createStandaloneInMemProcessEngineConfiguration();
    configuration.getProcessEnginePlugins().add(new ConnectProcessEnginePlugin());
    ProcessEngine engine = configuration.buildProcessEngine();
    try {
      HttpConnector http = Connectors.http();
      SoapHttpConnector soap = Connectors.soap();
      assertNotNull(http);
      assertNotNull(soap);

      String soapMessage = """
          <soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
            <soap:Body><ping/></soap:Body>
          </soap:Envelope>
          """;
      HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
      server.createContext("/http", exchange ->
          respond(exchange, "GET".equals(exchange.getRequestMethod()), "hello"));
      server.createContext("/soap", exchange -> respond(exchange,
          "POST".equals(exchange.getRequestMethod())
              && "ping".equals(exchange.getRequestHeaders().getFirst("SOAPAction"))
              && soapMessage.equals(
                  new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8)),
          soapMessage));
      server.start();
      try {
        String baseUrl = "http://127.0.0.1:" + server.getAddress().getPort();
        assertResponse("hello", http.createRequest().get().url(baseUrl + "/http").execute());
        assertResponse(
            soapMessage,
            soap.createRequest().url(baseUrl + "/soap")
                .contentType("text/xml; charset=UTF-8")
                .soapAction("ping").payload(soapMessage).execute());
      } finally {
        server.stop(0);
      }
    } finally {
      engine.close();
    }
  }

  private static void respond(HttpExchange exchange, boolean accepted, String body)
      throws IOException {
    try (exchange) {
      byte[] payload = body.getBytes(StandardCharsets.UTF_8);
      exchange.sendResponseHeaders(accepted ? 200 : 400, payload.length);
      exchange.getResponseBody().write(payload);
    }
  }

  private static void assertResponse(String expected, HttpResponse response) {
    try {
      assertEquals(Integer.valueOf(200), response.getStatusCode());
      assertEquals(expected, response.getResponse());
    } finally {
      response.close();
    }
  }
}
