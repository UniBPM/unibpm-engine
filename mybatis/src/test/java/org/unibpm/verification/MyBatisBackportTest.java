/*
 * Copyright 2026 REUNICO and contributors
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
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

package org.unibpm.verification;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNotNull;

import java.io.InputStream;
import java.security.MessageDigest;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.stream.Collectors;
import org.apache.ibatis.executor.loader.ResultLoaderMap;
import org.apache.ibatis.executor.loader.javassist.JavassistProxyFactory;
import org.apache.ibatis.mapping.BoundSql;
import org.apache.ibatis.mapping.SqlSource;
import org.apache.ibatis.ognl.OgnlRuntime;
import org.apache.ibatis.scripting.xmltags.XMLLanguageDriver;
import org.apache.ibatis.session.Configuration;
import org.junit.Test;

/** Checks the shipped MyBatis backport and normal mapper behavior. */
public class MyBatisBackportTest {

  @Test
  public void containsTheUpstreamOgnlRuntimeFixForCve2026113730() throws Exception {
    // OgnlRuntime from the relocated OGNL 3.4.16 in org.mybatis:mybatis:3.6.0.
    // Compare the loaded class bytes so a stale class with new metadata fails.
    try (InputStream input = OgnlRuntime.class.getResourceAsStream("OgnlRuntime.class")) {
      assertNotNull(input);
      StringBuilder digest = new StringBuilder(64);
      for (byte value : MessageDigest.getInstance("SHA-256").digest(input.readAllBytes())) {
        digest.append(String.format(Locale.ROOT, "%02x", value & 0xFF));
      }
      assertEquals(
          "f83ca3042eb3bbd4b4a4c3ad146dde99e6fb4743cceca488833dabe72f832579",
          digest.toString());
    }
  }

  @Test
  public void evaluatesMapperConditionsAndCollectionBindings() {
    String script = String.join("\n", "<script>", "select id from example",
        "<if test=\"enabled\">", "where id in",
        "<foreach collection=\"ids\" item=\"id\" open=\"(\" separator=\",\" close=\")\">",
        "#{id}", "</foreach>", "</if>", "</script>");
    SqlSource source =
        new XMLLanguageDriver().createSqlSource(new Configuration(), script, Map.class);

    BoundSql filtered = source.getBoundSql(Map.of("enabled", true, "ids", List.of(7, 9)));
    assertEquals("select id from example where id in (?,?)",
        filtered.getSql().replaceAll("\\s+", " ").replace(" ( ", " (").replace(" )", ")")
            .replace(" , ", ",").trim());
    List<Object> bindings = filtered.getParameterMappings().stream()
        .map(parameter -> filtered.getAdditionalParameter(parameter.getProperty()))
        .collect(Collectors.toList());
    assertEquals(List.of(7, 9), bindings);
    BoundSql unfiltered = source.getBoundSql(Map.of("enabled", false));
    assertEquals("select id from example", unfiltered.getSql().trim());
  }

  @Test
  public void loadsMapperPropertiesThroughTheRelocatedJavassistProxy() {
    Configuration configuration = new Configuration();
    ExampleRow row = new ExampleRow();
    row.setName("example");
    ExampleRow proxy = (ExampleRow) new JavassistProxyFactory().createProxy(
        row, new ResultLoaderMap(), configuration, configuration.getObjectFactory(),
        List.of(), List.of());

    assertNotEquals(ExampleRow.class, proxy.getClass());
    assertEquals("example", proxy.getName());
  }

  /** A fixture for the mapper result proxy. */
  public static class ExampleRow {
    private String name;

    public String getName() {
      return name;
    }

    public void setName(String name) {
      this.name = name;
    }
  }
}
