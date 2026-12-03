# Using UniBPM with Spring Boot 4 from the internal GitLab registry

This guide uses the `org.camunda.*` coordinates of the internal GitLab registry.
For the public `com.unibpm.engine` artifacts, see [the integration guide](INTEGRATION.md#spring-boot-41).

## Consumer dependencies

Use Java 17 or 21 and import the internal Boot 4 platform BOM:

```xml
<dependencyManagement>
  <dependencies>
    <dependency>
      <groupId>com.unibpm.engine</groupId>
      <artifactId>unibpm-engine-bom-spring-boot-4</artifactId>
      <version>7.25.3</version>
      <type>pom</type>
      <scope>import</scope>
    </dependency>
  </dependencies>
</dependencyManagement>
```

This BOM imports the supported fork catalogue and Boot 4.1.3, and manages all
seven Tomcat coordinates at 11.0.29 plus HttpClient 5.6.5 / HttpCore 5.4.4.
No copied Tomcat or HTTP overrides are required in the application.
If a separate Boot BOM import is retained, put the UniBPM platform import first.
Explicit application dependency-management entries still take precedence;
verify the resolved dependency tree when maintaining application overrides.
If the application inherits `spring-boot-starter-parent`, replace that parent
with `com.unibpm.engine:unibpm-engine-spring-boot-4-parent:7.25.3` (and an empty
`relativePath`). It retains Boot's build defaults and supplies the platform BOM.
Importing our BOM underneath the original Boot parent does not override its
inherited management. With a custom parent, select the platform BOM at the level
where Boot is managed and remove conflicting entries. Verify the resolved tree.

UniBPM Engine 7.25.3 uses Spring Boot 4.1 and Spring Framework 7.
For applications updating from an earlier starter, change the coordinates as follows.

| Earlier artifact | Current artifact |
| --- | --- |
| `camunda-bpm-spring-boot-starter` | `unibpm-engine-spring-boot-starter-4` |
| `camunda-bpm-spring-boot-starter-rest` | `unibpm-engine-spring-boot-starter-4-rest` |
| `camunda-bpm-spring-boot-starter-webapp` | `unibpm-engine-spring-boot-starter-4-webapp` |
| `camunda-bpm-spring-boot-starter-webapp-core` | `unibpm-engine-spring-boot-starter-4-webapp-core` |
| `camunda-engine-spring-6` | `unibpm-engine-spring-7` |

The starter group is `com.unibpm.engine.springboot`. The Spring engine
integration uses `com.unibpm.engine`. Replace the legacy artifacts in the application classpath. Shared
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

For applications already on Boot 4.0, also review the
[Boot 4.1 upgrade notes](https://github.com/spring-projects/spring-boot/wiki/Spring-Boot-4.1-Release-Notes#upgrading-from-spring-boot-40).
The platform aligns Tomcat to 11.0.29. Keep the platform's dependency
management and verify the application's resolved tree;
explicit application overrides can still select incompatible versions.

Rebuild the consumer Jib image and verify its Spring Security integration,
authentication, process applications, custom plugins, REST payloads, stored
Spin variables, async jobs and real PostgreSQL data. This fork does not change
the Camunda 7.24 SQL schema. Validate an upgrade using a database copy and
the previous application image before production rollout.

## Repository checks

`scripts/verify-supported-scope.sh` builds the product with tests.
`scripts/test-publication-consumer.sh` checks fresh Boot 4 consumers against staged
allowlisted artifacts. `UNIBPM_GENERATE_SBOM=true` adds a runtime SBOM.
`scripts/ci/run-postgresql16-tests.sh` checks the ephemeral PostgreSQL 16 service.

The [architecture decision](ADR-SPRING-BOOT-4.md) describes the implementation.
The [CI runbook](GITLAB-CI-RELEASE.md) describes the evidence to collect on the candidate.

## Keycloak identity provider

Для Boot 4 замените upstream `camunda-platform-7-keycloak:7.24.0` на
`com.unibpm.engine.extension:unibpm-engine-keycloak-spring-7:7.25.3`.
Не подключайте оба JAR одновременно. Настройки и Java-пакеты сохранены.
Используйте внутренний Boot 4 BOM из этой инструкции для управления HTTP-зависимостями.
Подробности: [модуль Keycloak](../extensions/keycloak-spring-7/README.md).
