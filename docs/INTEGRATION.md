# Встраивание UniBPM Engine

Для примеров нужен Maven-проект на Java 17. Укажите версию доступного
комплекта UniBPM Engine. В примерах используется версия `7.25.2`. До
публичной публикации можно использовать
[локально подготовленный Maven-репозиторий](PUBLIC-RELEASE.md#stage-public-maven-artifacts-locally).

## Java-приложение

Импортируйте BOM и добавьте движок. H2 используется только в этом локальном
примере. Для рабочего приложения настройте PostgreSQL и управление JDBC-пулом.

```xml
<properties>
  <unibpm.engine.version>7.25.2</unibpm.engine.version>
</properties>
<dependencyManagement>
  <dependencies>
    <dependency>
      <groupId>com.unibpm.engine</groupId>
      <artifactId>unibpm-engine-bom</artifactId>
      <version>${unibpm.engine.version}</version>
      <type>pom</type>
      <scope>import</scope>
    </dependency>
  </dependencies>
</dependencyManagement>
<dependencies>
  <dependency>
    <groupId>com.unibpm.engine</groupId>
    <artifactId>unibpm-engine</artifactId>
  </dependency>
  <dependency>
    <groupId>com.h2database</groupId>
    <artifactId>h2</artifactId>
    <version>2.4.240</version>
    <scope>runtime</scope>
  </dependency>
</dependencies>
```

Запустите небольшой процесс через публичный Java API. В приложении создайте
движок при старте и закройте его при остановке.

```java
import org.camunda.bpm.engine.ProcessEngineConfiguration;
import org.camunda.bpm.model.bpmn.Bpmn;

public class EmbeddedExample {
  public static void main(String[] args) {
    var engine = ProcessEngineConfiguration
        .createStandaloneInMemProcessEngineConfiguration()
        .buildProcessEngine();
    try {
      var model = Bpmn.createExecutableProcess("example")
          .camundaHistoryTimeToLive(1)
          .startEvent().userTask("review").endEvent().done();
      engine.getRepositoryService().createDeployment()
          .addModelInstance("example.bpmn", model).deploy();
      var instance = engine.getRuntimeService().startProcessInstanceByKey("example");
      var task = engine.getTaskService().createTaskQuery()
          .processInstanceId(instance.getId()).singleResult();
      engine.getTaskService().complete(task.getId());
    } finally {
      engine.close();
    }
  }
}
```

## Spring Boot 4.1

В приложении со своим родительским POM импортируйте платформенный BOM там,
где управляются зависимости Spring Boot. Он согласует версии UniBPM Engine,
Spring Boot и встроенного Tomcat.

```xml
<dependencyManagement>
  <dependencies>
    <dependency>
      <groupId>com.unibpm.engine</groupId>
      <artifactId>unibpm-engine-bom-spring-boot-4</artifactId>
      <version>7.25.2</version>
      <type>pom</type>
      <scope>import</scope>
    </dependency>
  </dependencies>
</dependencyManagement>
```

Если приложение наследуется от `spring-boot-starter-parent`, замените его
на родительский POM UniBPM Engine. Он уже подключает управление платформой.

```xml
<parent>
  <groupId>com.unibpm.engine</groupId>
  <artifactId>unibpm-engine-spring-boot-4-parent</artifactId>
  <version>7.25.2</version>
  <relativePath/>
</parent>
```

Добавьте стартер и драйвер. Для рабочего приложения замените H2 на
`org.postgresql:postgresql` и укажите параметры вашего источника данных.

```xml
<dependencies>
  <dependency>
    <groupId>com.unibpm.engine.springboot</groupId>
    <artifactId>unibpm-engine-spring-boot-starter-4</artifactId>
  </dependency>
  <dependency>
    <groupId>com.h2database</groupId>
    <artifactId>h2</artifactId>
    <scope>runtime</scope>
  </dependency>
</dependencies>
```

Запустите обычный класс с `@SpringBootApplication`. Spring создаст бин
`org.camunda.bpm.engine.ProcessEngine`, который можно внедрять в компоненты
приложения. Для локального запуска добавьте в `application.yml` настройки H2.

```yaml
spring:
  datasource:
    url: jdbc:h2:mem:unibpm
    username: sa
camunda:
  bpm:
    database:
      schema-update: "true"
```

Для REST API добавьте `unibpm-engine-spring-boot-starter-4-rest`, для Cockpit,
Tasklist и Admin — `unibpm-engine-spring-boot-starter-4-webapp`. У обоих
`groupId` равен `com.unibpm.engine.springboot`. Настройте аутентификацию и
права доступа перед открытием интерфейсов другим пользователям.

В итоговом `mvn dependency:tree` проверьте версию Spring Boot и наличие
единственного JAR движка. При переходе с Camunda следуйте
[руководству по миграции](MIGRATION.md).
