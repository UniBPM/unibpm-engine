# UniBPM Engine — корпоративный fork Camunda Platform 7

Этот документ — русскоязычная техническая точка входа для сопровождения
`reunico/unibpm-engine`. Он описывает состав следующего релиза
fork, границы поддержки и правила безопасного изменения. Детальные англоязычные
runbook и ADR остаются нормативными источниками для конкретных процедур.

Переход на Boot 4 описан в [инструкции](docs/SPRING-BOOT-4-MIGRATION.md) и
[новом ADR](docs/ADR-SPRING-BOOT-4.md). Boot 3 сохраняется отдельной линией.

## 1. Назначение

UniBPM Engine — сопровождаемый командой UniBPM fork Camunda Platform 7. Он нужен,
чтобы после последнего community-релиза Camunda 7 иметь контролируемую базу для
сопровождения совместимого движка, ограничить реально используемый Maven scope и
выпускать его через корпоративный GitLab Package Registry.

Текущая ветка разработки fork:

- upstream baseline: Camunda Platform `7.24.0`;
- commit baseline: `2d8b7ed86ba912991613a99eea25ce7c486604d9`;
- сборка: JDK 17, запуск готового Run 4: JDK 17–27, запуск Run 3: JDK 17 и 21;
- целевая СУБД для обязательной интеграционной проверки: PostgreSQL 16.

Исходный код ведётся в корпоративном GitLab-проекте
`reunico/unibpm-engine`. Политики видимости Git-проекта и чтения Package
Registry являются внешними настройками GitLab и не задаются файлами этого
репозитория.

## 2. Upstream baseline

В репозитории сохранены импортированная Git-история и исходное дерево Camunda.
Ветка совместимости `upstream/7.24` закреплена на неизменяемом commit baseline.
Скрипт [`scripts/ci/prepare-baseline.sh`](scripts/ci/prepare-baseline.sh)
проверяет наличие этого commit, точное положение baseline ref и то, что текущий
commit является его потомком.

Baseline нельзя перемещать, переписывать или заменять похожим snapshot. Нельзя
переписывать импортированную историю: она нужна для достоверного diff, будущих
security backport, проверки совместимости и аудита происхождения кода.

## 3. Runtime-архитектура UniBPM

Принятая архитектура зафиксирована в
[`docs/ADR-8037-MODULE-SCOPE.md`](docs/ADR-8037-MODULE-SCOPE.md):

- UniBPM собирает отдельное пользовательское Spring Boot-приложение;
- Camunda engine встраивается в это приложение;
- REST и Jakarta Webapps подключаются через Spring Boot starters;
- runtime использует Cockpit, Admin, объединённые ресурсы Tasklist и Spin JSON;
- образ приложения собирается в consumer-репозитории с помощью Jib.

Для других проектов собирается автономный UniBPM Engine Run на Boot 3 и Boot 4
в ZIP/TAR.GZ. По умолчанию используется Boot 4. [Сборка и запуск](docs/BUILDING.md).
Maven-пакеты для встраивания описаны в разделе [Maven Registry и consumer model](#15-maven-registry-и-consumer-model).
Репозиторий не собирает
production-образ и не задаёт standalone runtime для Tomcat, WildFly или
JBoss. Проверка реального Jib-образа, Compose/Helm и окружений dev/stage относится
к consumer/deployment stage.

## 4. Стратегия module scope

Из исходного дерева и сборки исключены Quarkus, WildFly, JBoss и standalone Tomcat.
[`scripts/compatibility/verify-no-module-removal.sh`](scripts/compatibility/verify-no-module-removal.sh)
проверяет сохранность остальных модулей относительно `upstream/7.24`.

Границы поддерживаемых модулей и релиза проверяют пять механизмов:

1. consumer-facing BOM;
2. deny-by-default publication allowlist;
3. ограниченный verification reactor;
4. CI compatibility/security gates;
5. release tooling с точной проверкой closure и координат.

Такой подход сохраняет upstream provenance, упрощает будущие rebase и backport,
не создаёт рискованную «хирургическую» переработку исходного дерева и при этом
сокращает поддерживаемую и публикуемую поверхность. Наличие модуля в Git или в
расширенном Maven reactor не означает поддержку и не разрешает публикацию.

## 5. Поддерживаемые runtime-артефакты

Состав внутренней публикации задают строки `runtime` в allowlist. Внутренний
BOM управляет теми же координатами. [Allowlist](ci/maven-publication-allowlist.txt).

### Spring Boot

- `org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-rest`
- `org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter`
- `org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-webapp`
- `org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-webapp-core`

### Spring Boot 4

- `org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-4`
- `org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-4-rest`
- `org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-4-webapp`
- `org.camunda.bpm.springboot:camunda-bpm-spring-boot-starter-4-webapp-core`
- `org.camunda.bpm:camunda-engine-spring-7`

### Engine и интеграция

- `org.camunda.bpm:camunda-engine-spring-6`
- `org.camunda.bpm:camunda-engine`
- `org.camunda.bpm:camunda-mybatis`
- `org.camunda.bpm:camunda-engine-rest-core-jakarta`

### Model API

- `org.camunda.bpm.model:camunda-bpmn-model`
- `org.camunda.bpm.model:camunda-xml-model`
- `org.camunda.bpm.model:camunda-cmmn-model`
- `org.camunda.bpm.model:camunda-dmn-model`

### DMN, FEEL и JUEL

- `org.camunda.bpm.juel:camunda-juel`
- `org.camunda.bpm.dmn:camunda-engine-dmn`
- `org.camunda.bpm.dmn:camunda-engine-feel-api`
- `org.camunda.bpm.dmn:camunda-engine-feel-juel`
- `org.camunda.bpm.dmn:camunda-engine-feel-scala`

### Commons

- `org.camunda.commons:camunda-commons-logging`
- `org.camunda.commons:camunda-commons-utils`
- `org.camunda.commons:camunda-commons-typed-values`

### Webapps

- `org.camunda.bpm.webapp:camunda-webapp-jakarta:jar:classes`
- `org.camunda.bpm.webapp:camunda-webapp-webjar`

### Keycloak для Spring 7

- `org.camunda.bpm.extension:camunda-platform-7-keycloak-spring-7`

### Spin

- `org.camunda.spin:camunda-spin-dataformat-json-jackson`
- `org.camunda.spin:camunda-spin-core`
- `org.camunda.bpm:camunda-engine-plugin-spin`

Тип и classifier входят в идентичность coordinate; особенно
важен classifier `classes` у `camunda-webapp-jakarta`.

## 6. Supporting POM

Для разрешения parent chain и BOM публикуются 16 supporting POM:

- `org.camunda.bpm:camunda-root`
- `org.camunda.bpm:camunda-parent`
- `org.camunda.bpm:camunda-database-settings`
- `org.camunda.bpm.model:camunda-model-apis`
- `org.camunda.commons:camunda-commons-root`
- `org.camunda.bpm.dmn:camunda-engine-dmn-root`
- `org.camunda.bpm:camunda-engine-plugins`
- `org.camunda.bpm:camunda-engine-rest-root`
- `org.camunda.spin:camunda-spin-root`
- `org.camunda.bpm.springboot.project:camunda-bpm-spring-boot-starter-root`
- `org.camunda.bpm.springboot.project:camunda-bpm-spring-boot-4-starter-root`
- `org.camunda.bpm.webapp:camunda-webapp-root`
- `org.camunda.bpm:camunda-bom-root`
- `org.camunda.bpm:camunda-bom`
- `org.camunda.bpm:camunda-bom-spring-boot-4`
- `org.camunda.bpm:camunda-spring-boot-4-parent`

Эти POM нужны для разрешимости поддерживаемых runtime-артефактов и не расширяют
runtime surface:

```text
31 runtime + 16 supporting POM = 47 coordinates in the internal GitLab registry
```

## 7. Компоненты вне публикации Maven

Run 4 поддерживается отдельным дистрибутивом; включённые в него Connect, LDAP,
Spin XML и OAuth2 проверяются в составе Run, без публикации как отдельных библиотек.

Следующие семейства сохранены в исходном дереве, но не входят в supported BOM и
publication allowlist:

- Connect;
- CDI;
- Java EE/EJB;
- legacy Javax REST/Webapps;
- официальные standalone External Task clients;
- Spin XML и all-formats;
- examples, QA projects и test utilities;
- Enterprise Edition artifacts.

Такие модули могут попасть в `-am` reactor как build/test dependency или source
donor. Само по себе это не даёт им статус поддерживаемых библиотек и не
разрешает загрузку в Maven Registry. Поддержка компонентов внутри Run описана выше.
Publication allowlist работает по принципу deny-by-default.

## 8. Spin и Connect

Spin сохранён намеренно. Архитектурный аудит consumer подтвердил прямое
использование Spin JSON/Jackson и engine plugin, а также сериализацию object
variables. Поэтому `camunda-spin-dataformat-json-jackson`, `camunda-spin-core` и
`camunda-engine-plugin-spin` входят в supported runtime closure.

Connect напрямую consumer не объявляет. В upstream Spring Boot starter остаётся
неизменённая optional-зависимость на Connect plugin, но Maven optional dependency
не распространяется downstream. Поэтому Connect может собираться в verification
reactor, однако отсутствует в BOM и allowlist.

## 9. Два разных Tomcat

Модуль standalone-дистрибутива `distro/tomcat` и его тестовые профили удалены.
Spring Boot и Run используют встроенный Tomcat из `tomcat-embed-*`.
Интеграционные тесты Java External Task Client поднимают встроенный Tomcat с двумя движками.

## 10. External Tasks

Server-side API и реализация `ExternalTaskService` являются частью
`camunda-engine` и могут использоваться embedded engine. Это не требует
публикации официального standalone Camunda External Task client.

Официальные client-модули находятся вне supported BOM и allowlist. Если
consumer действительно понадобится конкретный client artifact, его нельзя
добавлять «заодно»: требуется отдельная оценка dependency closure и изменение
scope по процедуре из раздела 19.

## 11. Webapps

Поддерживаемый embedded Webapp path состоит из двух артефактов:

```text
org.camunda.bpm.webapp:camunda-webapp-jakarta:jar:classes:7.25.2
org.camunda.bpm.webapp:camunda-webapp-webjar:jar:7.25.2
```

`classes` JAR содержит Jakarta-классы и ресурсы Cockpit/Admin/Tasklist, а Webjar
содержит статические ресурсы, необходимые Spring Boot Webapp starter. Основной
`camunda-webapp-jakarta` WAR используется в build path, но не публикуется.
Standalone WAR и legacy Javax Webapps не входят в supported release.

Внутренний allowlist включает Webjar как обязательную compile-зависимость
Webapp starter. Публичная карта преобразует `classes` в основной JAR
`unibpm-engine-webapp-jakarta-classes`. [Карта координат](ci/public-maven-coordinate-map.txt).

## 12. Совместимость с базой данных

Целевая интеграционная проверка выполняется с PostgreSQL 16 в job
`fork:postgresql16`. Job запускает временный `postgres:16`, проверяет реальную
версию сервера и выполняет `camunda-engine` reactor с upstream-профилями
`database,postgresql`. Production database не используется.

Основная СУБД — PostgreSQL. H2 используется в тестах и локальном Run.
Поддержка редакций Postgres Pro требует отдельного тестирования. Сборка исключает
Oracle, Db2, SQL Server, MySQL и MariaDB. Проверка совместимости
сравнивает сохранённые SQL-файлы PostgreSQL и H2, правила MyBatis и Liquibase
с `upstream/7.24`. Идентификаторы миграций и схема `ACT_*` сохранены.

Изменять `ACT_*`, SQL, MyBatis mappings, schema или migration resources без
отдельного архитектурного решения нельзя.

## 13. Compatibility guards

Job `fork:compatibility` проверяет:

- fork version и целостность Maven reactor;
- отсутствие изменений прежних third-party versions и точную политику новых модулей Boot 4;
- точное совпадение BOM с runtime-координатами из allowlist;
- publication manifest и dependency closure;
- database resources и `ACT_*` mappings;
- объявления Java packages;
- BPMN/DMN XML namespaces;
- публичные REST paths, HTTP methods и media contracts;
- отсутствие удаления baseline modules/POM.

Job `fork:negative-controls` намеренно вносит изолированные тестовые мутации и
доказывает, что guards fail closed. Он покрывает SQL, MyBatis `ACT_*`, Java
package, XML namespace, literal и constant-backed REST paths, third-party
version, удаление module POM и удаление Webjar из allowlist.

Сгенерированные отчёты — evidence, но не входные данные для решений о
совместимости. Сравнение всегда выполняется с immutable baseline.

## 14. BOM и versioning

Consumer-facing BOM:

```text
org.camunda.bpm:camunda-bom:7.25.2
```

Он управляет runtime-координатами из внутреннего allowlist.
Для Boot 4 используется `org.camunda.bpm:camunda-bom-spring-boot-4`: он также
управляет версиями Spring Boot, Tomcat и HTTP-транспорта.

## 15. Maven Registry и consumer model

Внутренний GitLab Maven Registry получает 47 координат под `org.camunda.*`
по [allowlist](ci/maven-publication-allowlist.txt). Проверка потребителя с пустым
кешем покрывает Boot 3 и Boot 4. Настройка реестра и политика доступа описаны в
[инструкции мейнтейнера](docs/GITLAB-CI-RELEASE.md).

Публичный комплект Maven Central содержит 29 координат под `com.unibpm.engine`
и его подгруппами. Правила переименования и состав комплекта задаёт
[карта координат](ci/public-maven-coordinate-map.txt). В комплект входят общие
runtime-библиотеки, артефакты Spring Boot 4, два BOM и родительский POM Boot 4.
Подключение описано в [руководстве по интеграции](docs/INTEGRATION.md).

## 16. Безопасность Maven publication

Publication разрешена только manual job `release:maven-publish` из защищённой
ветки `development`, без tag, при `CI_COMMIT_REF_PROTECTED=true`. Upload
сериализован resource group и использует короткоживущий `CI_JOB_TOKEN` через
GitLab header `Job-Token`. Статический Deploy Token для publication не нужен и
этим репозиторием не используется.

Перед первой записью pipeline:

1. завершает локальные проверки, сборку и fresh-consumer test;
2. вычисляет SHA-256 всех primary artifacts и POM;
3. делает authenticated preflight каждой удалённой координаты;
4. принимает только полностью `ABSENT` или byte-identical `IDENTICAL` state;
5. через GitLab GraphQL требует `SAFE_TARGETED_IMMUTABLE` для всех пакетов из allowlist;
6. публикует только allowlist через `deploy:deploy-file` в dependency order, BOM
   последним;
7. немедленно делает readback и сравнивает SHA-256;
8. пишет append-only progress и non-secret JSON/text receipt.

Обязательная group policy для семейства release:

```text
Maven Allow duplicates = ON
Exceptions = 7\.24\.0-unibpm\.[0-9]+|7\.25\.[0-9]+
```

В принятой GitLab-семантике matching exception запрещает duplicate для fork
version family, сохраняя поведение других Maven packages. Publisher принимает
только доказанный `SAFE_TARGETED_IMMUTABLE` и fail closed при неизвестной,
частичной или небезопасной политике.

GitLab Maven upload многофайловый и не считается атомарным. Поэтому safe resume
разрешён только для полностью identical coordinate; partial, conflicting и
unknown state останавливают release и требуют ручного восстановления. Final tag
создаётся позже по SHA из receipt, а tag pipeline не выполняет Maven write.

## 17. CI

Pipeline автоматически создаётся после push, обновления MR или создания release
tag и сразу виден в GitLab. Он ожидает на ручной job **`pipeline:start`**:
нажмите рядом с ней **Play**, после чего все проверки выполняются автоматически.
До этого runner не запускает сборку или тесты. Если открыт MR, для push создаётся
MR pipeline без дублирующего pipeline ветки. Перед merge запустите проверки на
последнем коммите MR, а после merge — в новом pipeline на `development`.

Read-only verification set после `pipeline:start`:

- `fork:toolchain` — Java 17 и Maven Wrapper 3.8.8;
- `fork:release-tooling-tests` — unit tests release tooling и manifest;
- `fork:checkstyle` — Checkstyle 3.5.0 только для Java diff fork;
- `fork:compatibility` — compatibility и scope guards;
- `fork:negative-controls` — доказательство fail-closed behavior;
- `fork:maven-verify` — six-root `-am clean verify`, tests включены;
- `fork:fresh-consumer` — разрешение release из изолированного cache;
- `fork:postgresql16` — engine tests на реальном PostgreSQL 16 service;
- `fork:sbom` — CycloneDX 1.6 и license policy;
- `fork:dependency-scan` — pinned OSV scan;
- `fork:camunda-run` — запуск готового архива, Webapp/REST, H2 и опциональные модули;
- `fork:docker-scope` — подтверждение отсутствия Docker target в fork repo.

Состав Maven reactor расширяется зависимостями выбранных модулей.
Фактический состав и результаты тестов фиксируются в отчёте сборки.

Только protected `development` дополнительно получает:

- `release:maven-policy` — live-проверка targeted immutability;
- ручная job `release:maven-publish` — публикация по внутреннему allowlist.

Pipeline защищённого тега `7.25.x` проверяет публичный ZIP и предоставляет
ручные jobs для публикации прошедшего аудит тега на GitHub, подписи
артефактов и публикации в Maven Central. [Процедура выпуска](docs/GITLAB-CI-RELEASE.md#publish-to-maven-central-from-gitlab).

## 18. Dependency scanning

`fork:sbom` создаёт **FORK PUBLICATION DEPENDENCY-EXPOSURE SBOM** для
synthetic consumer graph, а не SBOM фактического UniBPM Jib image. SBOM обязан
содержать все runtime-артефакты из allowlist с правильной версией и classifier. В том же job проверяются полнота license
metadata и точное соответствие approved license labels.

`fork:dependency-scan` сверяет контрольную сумму OSV-Scanner `2.4.0` до
запуска. Для публичного выпуска он проверяет Maven-комплект с Boot 4, Run 4
и Webapp. Critical, находки без известного уровня и ошибки сканирования
блокируют выпуск. Для High требуется исправление или согласованное исключение
для конкретной версии и advisory. Medium оформляются как дефекты, Low
сохраняются в отчёте. Для внутреннего стека CI выпускает отдельный отчёт.
[Политика и реестр исключений](docs/GITLAB-CI-RELEASE.md#sbom-and-dependency-scan-scope).

## 19. Как добавить ранее неподдерживаемый artifact

Расширение scope выполняется только для следующей fork-версии:

1. доказать потребность реального consumer;
2. построить полный direct/transitive dependency и parent/BOM closure;
3. зафиксировать архитектурное решение и обновить supported/unsupported scope;
4. добавить точную runtime coordinate в custom BOM;
5. добавить runtime artifact и необходимые supporting POM в publication
   allowlist;
6. обновить manifests, compatibility/scope guards и negative controls;
7. выполнить supported reactor и fresh-cache consumer verification;
8. повторить PostgreSQL, SBOM, license и dependency-scan gates;
9. выполнить публикацию через release pipeline.

Нельзя добавлять coordinate только потому, что её модуль уже существует или
собирается. Нельзя дописывать artifact в уже опубликованный release и нельзя
перезаписывать существующую версию.

## 20. Правила и запрещённые изменения

Без отдельного архитектурного решения запрещено:

- переписывать Git history, baseline ref или upstream provenance;
- менять существующие `org.camunda.*` packages, публичные API, REST contracts,
  XML/BPMN/DMN namespaces или serialization formats;
- менять schema и структуры `ACT_*`;
- обновлять third-party versions «заодно»;
- добавлять Enterprise code или artifacts;
- физически удалять retained modules;
- скрыто расширять BOM, allowlist или publication order;
- добавлять новые app-server/Docker runtime или расширять состав Run без обновления его проверок;
- коммитить secrets, access tokens, Maven settings с credentials, private keys
  или environment dumps;
- публиковать вне разрешённых веток и тегов для выбранного реестра;
- перезаписывать уже опубликованную release-версию.

Без изменения runtime-кода обычно безопасны уточнения документации и отчётов,
которые не используются guards как источник решения. Любое изменение Java,
POM, dependency, BOM, allowlist, CI/release scripts или compatibility surface
требует полного review соответствующих gates.

## 21. Источники истины

Основные machine-readable источники:

- [`bom/camunda-bom/pom.xml`](bom/camunda-bom/pom.xml) — supported runtime BOM;
- [`ci/maven-publication-allowlist.txt`](ci/maven-publication-allowlist.txt) —
  единственный разрешённый publication surface;
- [`ci/maven-verify-roots.txt`](ci/maven-verify-roots.txt) — корни verification
  reactor;
- [`.gitlab/ci/fork-release.yml`](.gitlab/ci/fork-release.yml) — фактические jobs,
  rules, needs и artifacts;
- [`scripts/publish-allowlisted-artifacts.sh`](scripts/publish-allowlisted-artifacts.sh)
  — publication order и fail-closed write flow;
- [`scripts/lib/fork_release.py`](scripts/lib/fork_release.py) — version, closure,
  BOM, manifest и compatibility policy;
- [`build/reports/publication-manifest.json`](build/reports/publication-manifest.json)
  и [`build/reports/publication-manifest.txt`](build/reports/publication-manifest.txt)
  — generated publication evidence;
- [`build/reports/bom-scope-report.txt`](build/reports/bom-scope-report.txt) — BOM
  evidence;
- [`build/reports/verification-reactor.txt`](build/reports/verification-reactor.txt)
  — reactor/test evidence.

Архитектурное обоснование и процедуры:

- [`docs/ADR-8037-MODULE-SCOPE.md`](docs/ADR-8037-MODULE-SCOPE.md);
- [`docs/MODULE-SCOPE.md`](docs/MODULE-SCOPE.md);
- [`docs/PUBLICATION-SCOPE.md`](docs/PUBLICATION-SCOPE.md);
- [`docs/COMPATIBILITY-GUARDS.md`](docs/COMPATIBILITY-GUARDS.md);
- [`docs/GITLAB-CI-RELEASE.md`](docs/GITLAB-CI-RELEASE.md);
- [`docs/MAVEN-PUBLICATION.md`](docs/MAVEN-PUBLICATION.md);
- [`docs/VERSIONING.md`](docs/VERSIONING.md).

Если этот документ противоречит machine-readable release configuration,
авторитетна machine-readable configuration.

## Релизы

- [UniBPM Engine 7.24.0-unibpm.1 — release notes и evidence](docs/releases/7.24.0-unibpm.1/RELEASE-NOTES.ru.md).
- [Подключение Spring Boot 4](docs/SPRING-BOOT-4-MIGRATION.md).
