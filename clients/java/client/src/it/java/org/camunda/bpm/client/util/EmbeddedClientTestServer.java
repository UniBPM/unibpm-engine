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

package org.camunda.bpm.client.util;

import static org.camunda.bpm.client.util.PropertyUtil.CAMUNDA_ENGINE_REST;

import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import org.apache.catalina.Context;
import org.apache.catalina.Host;
import org.apache.catalina.LifecycleException;
import org.apache.catalina.connector.Connector;
import org.apache.catalina.startup.Tomcat;
import org.apache.tomcat.util.scan.StandardJarScanner;
import org.camunda.bpm.container.impl.tomcat.TomcatBpmPlatformBootstrap;
import org.junit.runner.Description;
import org.junit.runner.Result;
import org.junit.runner.notification.RunListener;

/** Starts the REST API and the process application for the client integration tests. */
public class EmbeddedClientTestServer extends RunListener {

  private Tomcat tomcat;
  private String previousRestUrl;

  @Override
  public void testRunStarted(Description description) throws Exception {
    previousRestUrl = System.getProperty(CAMUNDA_ENGINE_REST);
    Path buildDirectory = Path.of(System.getProperty("client.it.buildDirectory"));
    Path base = Files.createTempDirectory(buildDirectory, "client-it-tomcat-");
    Path conf = Files.createDirectory(base.resolve("conf"));
    Path webapps = Files.createDirectory(base.resolve("webapps"));
    try (InputStream platform = getClass().getResourceAsStream("/tomcat/bpm-platform.xml")) {
      Files.copy(platform, conf.resolve("bpm-platform.xml"));
    }

    tomcat = new Tomcat();
    tomcat.setBaseDir(base.toString());
    tomcat.setAddDefaultWebXmlToWebapp(false);
    tomcat.setPort(0);

    try {
      Connector connector = tomcat.getConnector();
      connector.setProperty("address", "127.0.0.1");
      tomcat.getServer().addLifecycleListener(new TomcatBpmPlatformBootstrap());
      Host host = tomcat.getHost();
      host.setAppBase(webapps.toString());
      host.setAutoDeploy(false);

      Context rest = deployWar("/engine-rest", System.getProperty("client.it.restWar"));
      Path restDescriptor = base.resolve("rest-web.xml");
      try (InputStream descriptor = getClass().getResourceAsStream("/tomcat/rest-web.xml")) {
        Files.copy(descriptor, restDescriptor);
      }
      rest.setAltDDName(restDescriptor.toString());
      Context processApplication = deployWar("/engine-variable-test",
          System.getProperty("client.it.processApplicationWar"));
      tomcat.start();

      int port = connector.getLocalPort();
      if (port < 1 || !rest.getState().isAvailable()
          || !processApplication.getState().isAvailable()) {
        throw new IllegalStateException("Embedded Tomcat failed to start a test application");
      }
      System.setProperty(CAMUNDA_ENGINE_REST, "http://127.0.0.1:" + port + "/engine-rest");
    } catch (Exception | LinkageError startupFailure) {
      try {
        stopTomcat();
      } catch (LifecycleException stopFailure) {
        startupFailure.addSuppressed(stopFailure);
      }
      throw startupFailure;
    }
  }

  @Override
  public void testRunFinished(Result result) throws Exception {
    try {
      stopTomcat();
    } finally {
      if (previousRestUrl == null) {
        System.clearProperty(CAMUNDA_ENGINE_REST);
      } else {
        System.setProperty(CAMUNDA_ENGINE_REST, previousRestUrl);
      }
    }
  }

  private Context deployWar(String contextPath, String path) {
    Context context = tomcat.addWebapp(contextPath, path);
    ((StandardJarScanner) context.getJarScanner()).setScanClassPath(false);
    return context;
  }

  private void stopTomcat() throws LifecycleException {
    if (tomcat != null) {
      Tomcat server = tomcat;
      tomcat = null;
      try {
        server.stop();
      } finally {
        server.destroy();
      }
    }
  }
}
