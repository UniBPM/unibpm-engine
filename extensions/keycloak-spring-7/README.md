# Keycloak identity provider для Spring 7

Модуль адаптирует community-расширение Keycloak для нашего Camunda 7.24 / Spring
Boot 4.1.2 / Spring Framework 7. Исходники находятся здесь, в `src/main/java`;
скачивать исходники с GitHub во время сборки не требуется.

Источник: [camunda-community-hub/camunda-platform-7-keycloak, тег 7.24.0](https://github.com/camunda-community-hub/camunda-platform-7-keycloak/tree/7.24.0),
commit `ec49655ed70bfd21d75fdf66a2d1e563cd8fcc0b`, каталог `extension/src/main`.
Это публичное community-расширение под Apache License 2.0. Лицензия и сведения
об изменениях включены в JAR: `META-INF/LICENSE`, `META-INF/NOTICE`.

## Что изменено

- `StringUtils.isEmpty` заменён на `hasLength` с сохранением проверки null/пустой строки.
- `ResponseEntity.getStatusCodeValue()` заменён на `getStatusCode().value()`.
- Все исходники пересобираются против Spring 7: это также выбирает новые
  сигнатуры конструкторов `HttpEntity` с `HttpHeaders`. Простая подмена Spring JAR
  у старого скомпилированного расширения этого не делает.
- Java-пакеты, класс `KeycloakIdentityProviderPlugin` и настройки сохранены.
  Код отформатирован под проверки форка; публичные имена API сохранены.
- Зависимости управляются существующим Boot 4 parent форка; bytecode — Java 17.
- HTTP-транспорт использует HttpClient 5.6.5 / HttpCore 5.4.4 и сохраняет
  исправления CVE-2026-64607, CVE-2026-54399 и CVE-2026-54428, добавленные
  при переходе с исходного Boot 4.0.8 BOM.
  Основание: [Apache HttpClient 5.6.3](https://github.com/apache/httpcomponents-client/releases/tag/rel/v5.6.3)
  и [Apache HttpCore 5.4.3](https://github.com/apache/httpcomponents-core/releases/tag/rel/v5.4.3).

Не импортированы отдельные upstream-модули `extension-jwt`, `extension-run`,
`extension-all` и примеры. Этот модуль предоставляет identity provider, а
настройка браузерного SSO и проверки JWT остаётся в приложении. В Run плагин
автоматически не включается. Boot 3 продолжает использовать прежний плагин.

## Сборка

Все команды ниже выполняются **из корня этого репозитория**. Для общей сборки
нужен JDK 17; установите `JAVA_HOME` на него. Тесты модуля также рассчитаны на JDK 21.

Отдельно проверить плагин и необходимые ему модули из исходников:

```bash
./mvnw -B -ntp -pl :camunda-platform-7-keycloak-spring-7 -am clean verify
```

Для последующей автономной работы установить зависимости и BOM в локальный кеш:

```bash
./mvnw -B -ntp -pl :camunda-bom,:camunda-bom-spring-boot-4,:camunda-platform-7-keycloak-spring-7 -am install
```

После этого собирать только плагин:

```bash
./mvnw -B -ntp -f extensions/keycloak-spring-7/pom.xml clean verify
```

Вместо локальной установки можно настроить Maven на наш GitLab Maven Registry,
где уже опубликована согласованная версия форка; см. [публикацию Maven](../../docs/MAVEN-PUBLICATION.md).
Без доступного BOM и зависимостей форка автономная сборка не заработает.

Результат: `extensions/keycloak-spring-7/target/camunda-platform-7-keycloak-spring-7-*.jar`.
Для установки этого JAR в локальный Maven-кеш замените `verify` на `install`.

## Общая сборка и релиз

Плагин входит в reactor, `ci/maven-verify-roots.txt`, BOM и publication allowlist.
`./scripts/verify-supported-scope.sh` собирает его вместе с общим поддерживаемым
набором. Новая job не нужна: действующие `fork:maven-verify`, `fork:fresh-consumer`,
SBOM/security jobs и `release:maven-publish` включают этот артефакт.

## Подключение к приложению Boot 4

Удалите зависимость `camunda-platform-7-keycloak:7.24.0` и добавьте:

```xml
<dependency>
  <groupId>org.camunda.bpm.extension</groupId>
  <artifactId>camunda-platform-7-keycloak-spring-7</artifactId>
  <version>7.25.1</version>
</dependency>
```

Для Boot 4 импортируйте публичный BOM платформы:

```xml
<dependencyManagement>
  <dependencies>
    <dependency>
      <groupId>org.camunda.bpm</groupId>
      <artifactId>camunda-bom-spring-boot-4</artifactId>
      <version>7.25.1</version>
      <type>pom</type>
      <scope>import</scope>
    </dependency>
  </dependencies>
</dependencyManagement>
```

Он включает согласованные версии форка, Boot 4.1.2, Tomcat и HTTP-транспорта.
Версию зависимости плагина тогда можно опустить. Отдельные HTTP-overrides не нужны.

Если приложение наследуется от `spring-boot-starter-parent`, замените его нашим
публичным parent, который сохраняет настройки сборки Boot и включает наш BOM:

```xml
<parent>
  <groupId>org.camunda.bpm</groupId>
  <artifactId>camunda-spring-boot-4-parent</artifactId>
  <version>7.25.1</version>
  <relativePath/>
</parent>
```

Простой импорт BOM поверх исходного Boot parent недостаточен: унаследованный
`dependencyManagement` имеет приоритет. Для собственного parent импортируйте
наш BOM на том уровне, где выбирается Spring Boot, перед другими BOM; удалите
конфликтующее управление версиями. Явные версии приложения всё ещё имеют
приоритет. Boot 3 продолжает использовать прежний `camunda-bom`.

Не оставляйте оба плагина одновременно: Java-пакеты у них одинаковые.
Существующий bean `KeycloakIdentityProviderPlugin` и его настройки сохраняются.
Также проверен вариант `@Component` + `@ConfigurationProperties(prefix="plugin.identity.keycloak")`.
Один JAR сам по себе не настраивает сервер Keycloak и SSO.

## Проверки

`KeycloakRuntimeSmokeTest` запускает настоящий движок в Boot 4 с H2 и локальным
HTTP-сервером, имитирующим Keycloak. Проверяются запрос service-account token,
Authorization header, получение группы администраторов, создание разрешений,
запросы пользователей/групп и отказ запуска при неправильных credentials или
отсутствующей admin group.

`KeycloakHttpCompatibilityTest` проверяет обновление токена, повтор после 401,
ограничение повторов для String/URI, кодирование полей формы и обработку неправильных ответов. Эти же тесты выполняются
в fresh consumer **из собранного JAR**, с отдельным пустым Maven-кешем.
Это проверка HTTP-контракта и совместимости библиотек; перед выкладкой остаётся
проверить реальный realm и вход через SSO на тестовом UniBPM.
