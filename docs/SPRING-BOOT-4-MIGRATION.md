# Using UniBPM with Spring Boot 4

The `7.24.0-unibpm.2` source line adds Boot 4 integration while retaining Boot 3.
Artifact availability still depends on the protected release publication job.

## Consumer dependencies

Use Java 17 or later and import the matching Boot BOM before the UniBPM BOM:

```xml
<properties>
  <unibpm.tomcat.version>11.0.26</unibpm.tomcat.version>
</properties>
<dependencyManagement>
  <dependencies>
    <dependency>
      <groupId>org.apache.tomcat</groupId>
      <artifactId>tomcat-annotations-api</artifactId>
      <version>${unibpm.tomcat.version}</version>
    </dependency>
    <dependency>
      <groupId>org.apache.tomcat</groupId>
      <artifactId>tomcat-jdbc</artifactId>
      <version>${unibpm.tomcat.version}</version>
    </dependency>
    <dependency>
      <groupId>org.apache.tomcat</groupId>
      <artifactId>tomcat-jsp-api</artifactId>
      <version>${unibpm.tomcat.version}</version>
    </dependency>
    <dependency>
      <groupId>org.apache.tomcat.embed</groupId>
      <artifactId>tomcat-embed-core</artifactId>
      <version>${unibpm.tomcat.version}</version>
    </dependency>
    <dependency>
      <groupId>org.apache.tomcat.embed</groupId>
      <artifactId>tomcat-embed-el</artifactId>
      <version>${unibpm.tomcat.version}</version>
    </dependency>
    <dependency>
      <groupId>org.apache.tomcat.embed</groupId>
      <artifactId>tomcat-embed-jasper</artifactId>
      <version>${unibpm.tomcat.version}</version>
    </dependency>
    <dependency>
      <groupId>org.apache.tomcat.embed</groupId>
      <artifactId>tomcat-embed-websocket</artifactId>
      <version>${unibpm.tomcat.version}</version>
    </dependency>
    <dependency>
      <groupId>org.springframework.boot</groupId>
      <artifactId>spring-boot-dependencies</artifactId>
      <version>4.0.8</version>
      <type>pom</type>
      <scope>import</scope>
    </dependency>
    <dependency>
      <groupId>org.camunda.bpm</groupId>
      <artifactId>camunda-bom</artifactId>
      <version>7.24.0-unibpm.2</version>
      <type>pom</type>
      <scope>import</scope>
    </dependency>
  </dependencies>
</dependencyManagement>
```

The explicit Tomcat entries are required with the imported Boot 4.0.8 BOM:
it still manages 11.0.24, affected by the
[Tomcat advisories fixed in 11.0.26](https://tomcat.apache.org/security-11.html#Fixed_in_Apache_Tomcat_11.0.26).
The starter's own dependency management cannot override the consuming
application's BOM. Setting `tomcat.version` alone works when inheriting
`spring-boot-starter-parent`, but does not override an imported Boot BOM.
Keep all seven coordinates aligned, including optional JDBC/JSP modules;
management entries do not add these modules to the runtime. This override
belongs only to the Boot 4 application. Boot 3 stays on its existing BOM.
Remove the override only after adopting and testing a Boot BOM that manages
the fixed Tomcat release or newer.

| Boot 3 dependency | Boot 4 dependency |
| --- | --- |
| `camunda-bpm-spring-boot-starter` | `camunda-bpm-spring-boot-starter-4` |
| `camunda-bpm-spring-boot-starter-rest` | `camunda-bpm-spring-boot-starter-4-rest` |
| `camunda-bpm-spring-boot-starter-webapp` | `camunda-bpm-spring-boot-starter-4-webapp` |
| `camunda-bpm-spring-boot-starter-webapp-core` | `camunda-bpm-spring-boot-starter-4-webapp-core` |
| `camunda-engine-spring-6` | `camunda-engine-spring-7` |

Starter groupId remains `org.camunda.bpm.springboot`; Spring engine groupId
remains `org.camunda.bpm`. Keep one line per application classpath. Shared
engine, model, REST, Webjar and Spin artifacts keep their coordinates.

The Boot 4 starter includes JDBC autoconfiguration. JPA, Actuator and web
dependencies remain application choices. Applications using JPA must add
`spring-boot-starter-data-jpa` explicitly. JSON variables and engine REST
continue using Jackson 2; application MVC may use Jackson 3 concurrently.
Review custom ObjectMapper beans and JSON serializers before deployment.

## Application changes and acceptance

Follow the [Spring Boot 4 migration guide](https://github.com/spring-projects/spring-boot/wiki/Spring-Boot-4.0-Migration-Guide)
for the application itself. In particular, custom health contributors use
`org.springframework.boot.health.contributor`; Jersey autoconfiguration uses
`org.springframework.boot.jersey.autoconfigure`. Error-message configuration
uses `spring.web.error.include-message`, replacing `server.error.include-message`.
Keep production error visibility at the application's intended setting.

Rebuild the consumer Jib image and verify its Spring Security integration,
authentication, process applications, custom plugins, REST payloads, stored
Spin variables, async jobs and real PostgreSQL data. This fork does not change
the Camunda 7.24 SQL schema. Validate an upgrade using a database copy and
the previous application image before production rollout.

## Repository checks

`scripts/verify-supported-scope.sh` builds both lines with tests.
`scripts/test-publication-consumer.sh` checks fresh consumers against staged
allowlisted artifacts and executes the runtime test for each Boot version.
`scripts/ci/run-postgresql16-tests.sh` performs PostgreSQL checks against the
ephemeral CI service. `UNIBPM_GENERATE_SBOM=true` additionally produces separate
Boot 3/4 SBOMs and the combined release inventory.

The [architecture decision](ADR-SPRING-BOOT-4.md) describes the implementation.
The [verification report](SPRING-BOOT-4-IMPLEMENTATION.md) records local results
and the remaining CI and consumer acceptance work.

## Keycloak identity provider

Для Boot 4 замените upstream `camunda-platform-7-keycloak:7.24.0` на
`org.camunda.bpm.extension:camunda-platform-7-keycloak-spring-7:7.24.0-unibpm.2`.
Не подключайте оба JAR одновременно. Настройки и Java-пакеты сохранены.
Для BOM Boot 4.0.8 также добавьте overrides HttpClient / HttpCore из
[инструкции модуля Keycloak](../extensions/keycloak-spring-7/README.md):
иначе BOM приложения вернёт прежние уязвимые версии HTTP-транспорта.
