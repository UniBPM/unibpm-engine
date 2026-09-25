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
- версия fork: `7.24.0-unibpm.2`;
- сборка и CI: JDK 17; запуск готового Camunda Run на Boot 3/4: JDK 17 или 21;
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

Для других проектов дополнительно собирается самостоятельный Camunda BPM Run
на Boot 3 и Boot 4 в ZIP/TAR.GZ (по умолчанию Boot 4): [сборка и локальный запуск](docs/BUILDING.md). Его внутренние
модули не входят в публичные 43 Maven-координаты. Репозиторий не собирает
production-образ и не задаёт standalone runtime для Tomcat, WildFly или
JBoss. Проверка реального Jib-образа, Compose/Helm и окружений dev/stage относится
к consumer/deployment stage.

## 4. Стратегия module scope

**Исходный код неиспользуемых модулей физически не удалён.** Проверка diff с
`upstream/7.24` не показывает удалённых файлов, а
[`scripts/compatibility/verify-no-module-removal.sh`](scripts/compatibility/verify-no-module-removal.sh)
запрещает удаление baseline POM.

Граница fork задаётся не удалением каталогов, а пятью независимыми механизмами:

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

Авторитетный список — 29 строк `runtime` в
[`ci/maven-publication-allowlist.txt`](ci/maven-publication-allowlist.txt). BOM
управляет теми же 29 координатами.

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

### Spin

- `org.camunda.spin:camunda-spin-dataformat-json-jackson`
- `org.camunda.spin:camunda-spin-core`
- `org.camunda.bpm:camunda-engine-plugin-spin`

Для всех координат в этом релизе используется версия
`7.24.0-unibpm.2`. Тип и classifier входят в идентичность coordinate; особенно
важен classifier `classes` у `camunda-webapp-jakarta`.

## 6. Supporting POM

Для разрешения parent chain и BOM публикуются 14 supporting POM:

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

Эти POM нужны для разрешимости поддерживаемых runtime-артефактов и не расширяют
runtime surface:

```text
29 runtime + 14 supporting POM = 43 publication coordinates
```

## 7. Scope вне публичной Maven-публикации

Run 4 поддерживается отдельным дистрибутивом; включённые в него Connect, LDAP,
Spin XML и OAuth2 проверяются в составе Run, без публикации как отдельных библиотек.

Следующие семейства сохранены в исходном дереве, но не входят в supported BOM и
publication allowlist:

- Connect;
- CDI;
- Java EE/EJB;
- WildFly, WildFly 26 и JBoss;
- standalone Tomcat distributions;
- Quarkus extension;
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

Нужно различать:

- `distro/tomcat` — standalone-дистрибутив Camunda; он не поддерживается и не
  публикуется;
- `tomcat-embed-*` — обычные runtime-зависимости Spring Boot web application.

Исключение standalone-дистрибутива не означает удаление embedded Tomcat из
consumer runtime. `tomcat-embed-*` является частью стороннего dependency closure
Spring Boot, а не отдельным поддерживаемым fork artifact из allowlist.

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
org.camunda.bpm.webapp:camunda-webapp-jakarta:jar:classes:7.24.0-unibpm.2
org.camunda.bpm.webapp:camunda-webapp-webjar:jar:7.24.0-unibpm.2
```

`classes` JAR содержит Jakarta-классы и ресурсы Cockpit/Admin/Tasklist, а Webjar
содержит статические ресурсы, необходимые Spring Boot Webapp starter. Основной
`camunda-webapp-jakarta` WAR используется в build path, но не публикуется.
Standalone WAR и legacy Javax Webapps не входят в supported release.

Именно обязательная compile-зависимость starter на Webjar была причиной
исправления ранней модели с 23 до 24 runtime-координат. Отдельная интеграция
Spring Boot 4 добавляет ещё пять координат, доводя текущий список до 29.

## 12. Совместимость с базой данных

Целевая интеграционная проверка выполняется с PostgreSQL 16 в job
`fork:postgresql16`. Job запускает временный `postgres:16`, проверяет реальную
версию сервера и выполняет `camunda-engine` reactor с upstream-профилями
`database,postgresql`. Production database не используется.

Fork не содержит намеренного изменения Camunda schema, таблиц `ACT_*` или
собственной Camunda database migration. Текущий guard сравнивает 607
управляемых database resources с `upstream/7.24`: 546 SQL, 57 XML/MyBatis с
`ACT_*`, три Liquibase resource и один другой database resource.

Изменять `ACT_*`, SQL, MyBatis mappings, schema или migration resources без
отдельного архитектурного решения нельзя.

## 13. Compatibility guards

Job `fork:compatibility` проверяет:

- fork version и целостность Maven reactor;
- отсутствие изменений прежних third-party versions и точную политику новых модулей Boot 4;
- точное совпадение BOM с 29 runtime coordinates;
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
org.camunda.bpm:camunda-bom:7.24.0-unibpm.2
```

Он управляет ровно 29 runtime coordinates и не рекламирует retained modules.
Версии fork следуют схеме `7.24.0-unibpm.N`. Переход на другой upstream baseline
или изменение compatibility policy требует отдельного архитектурного решения.

Опубликованная release-версия неизменяема. Исправление выпускается только новым
значением `N`; перезаписывать уже выпущенные `7.24.0-unibpm.N` нельзя. Для следующего выпуска
необходимо согласованно обновить versioned POM, allowlist, BOM, manifests,
release tooling и проверки, а не только создать новый tag.

## 15. Maven Registry и consumer model

Для текущего GitLab-проекта publication endpoint вычисляется из predefined CI
variables как `${CI_API_V4_URL}/projects/${CI_PROJECT_ID}/packages/maven`.
Проверки фиксируют project ID `14`, project path `reunico/unibpm-engine` и тот же
origin, что даёт текущий endpoint:

```text
https://scm.reunico.com/api/v4/projects/14/packages/maven
```

UniBPM подключает этот Maven repository, импортирует custom BOM и использует
поддерживаемые starters/plugins с одной fork-версией. Fresh-consumer test
проверяет `dependency:tree`, `dependency:go-offline` и tests с пустым Maven
cache, все 43 publication coordinates, отдельные runtime-графы Boot 3 и Boot 4, Webjar,
Jakarta classes classifier, REST, Spring 6/7 и Spin JSON; выполняет запуск, транзакции, job executor и Webapp login.

Режим чтения Registry не задаётся репозиторием. Если в текущем окружении GitLab
Package Registry настроен на anonymous read, эта настройка является внешней
GitLab-конфигурацией; код fork её не включает и не доказывает. Для production
consumer необходимо отдельно подтвердить фактическую политику доступа GitLab.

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
5. через GitLab GraphQL требует `SAFE_TARGETED_IMMUTABLE` для всех 43 packages;
6. публикует только allowlist через `deploy:deploy-file` в dependency order, BOM
   последним;
7. немедленно делает readback и сравнивает SHA-256;
8. пишет append-only progress и non-secret JSON/text receipt.

Обязательная group policy для семейства release:

```text
Maven Allow duplicates = ON
Exceptions = 7\.24\.0-unibpm\.[0-9]+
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

Текущий verification reactor содержит 50 Maven projects и зафиксированный
успешный отчёт с 21 603 tests. Reactor шире publication scope: это ожидаемо.

Только protected `development` дополнительно получает:

- `release:maven-policy` — live-проверка targeted immutability;
- manual `release:maven-publish` — publication 43 coordinates.

Pipeline release tag также ожидает `pipeline:start`, затем выполняет read-only
verification и не публикует Maven artifacts.

## 18. Dependency scanning

`fork:sbom` создаёт **FORK PUBLICATION DEPENDENCY-EXPOSURE SBOM** для
synthetic consumer graph, а не SBOM фактического UniBPM Jib image. SBOM обязан
содержать все 29 runtime artifacts с правильной версией/classifier и не должен
содержать неподдерживаемые fork modules. В том же job проверяются полнота license
metadata и точное соответствие approved license labels.

`fork:dependency-scan` использует OSV-Scanner `2.4.0`. Binary и официальный
checksum input проверяются до запуска. Для первого релиза действует политика
`REPORT_ONLY_FOR_FINDINGS`: корректно полученные findings сохраняются в отчёте,
но сами по себе не делают job failed. Это не означает, что CVE исправлены или
приняты навсегда.

Ошибки скачивания, checksum, запуска scanner, сети/advisory service, пустой или
повреждённый SBOM, malformed output и противоречивый result fail closed.
Полный JSON и summary с уровнями severity сохраняются как CI artifacts.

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
9. выпустить новое значение `7.24.0-unibpm.N`.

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
- публиковать из feature branch, tag pipeline или unprotected ref;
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

## 22. Текущее состояние релиза

Ветка Spring Boot 4 готовит версию `7.24.0-unibpm.2`: 29 runtime artifacts,
14 supporting POM, всего 43 coordinates. Публикация версии 2 из этой ветки
не выполнялась. Локальные проверки и их границы описаны в
[отчёте реализации](docs/SPRING-BOOT-4-IMPLEMENTATION.md).

Для выпуска требуются проверки reviewed commit в CI, protected publication,
receipt и acceptance отдельного приложения UniBPM. Локальная сборка не
подтверждает доступность новой версии в Maven Registry.

## Релизы

- [UniBPM Engine 7.24.0-unibpm.1 — release notes и evidence](docs/releases/7.24.0-unibpm.1/RELEASE-NOTES.ru.md).
- [Подключение Spring Boot 4 в версии 7.24.0-unibpm.2](docs/SPRING-BOOT-4-MIGRATION.md).
