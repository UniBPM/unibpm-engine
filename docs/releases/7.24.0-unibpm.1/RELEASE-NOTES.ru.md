# UniBPM Engine 7.24.0-unibpm.1

## Назначение релиза

Первый контролируемый корпоративный релиз fork Camunda Platform 7.24.0
Community Edition для UniBPM. Релиз закрепляет исходную базу, поддерживаемый
Maven scope и управляемую публикацию в корпоративный GitLab Package Registry.
Потребительское приложение и его Jib-образ собираются отдельно.

## Базовая версия

| Параметр | Значение |
| --- | --- |
| Upstream | Camunda Platform 7.24.0 CE |
| Upstream SHA | `2d8b7ed86ba912991613a99eea25ce7c486604d9` |
| Fork / Git tag | `7.24.0-unibpm.1` |
| Исходный commit Maven release | `92dc17a3bf58e04820ee26de1289aaf4130e8b12` |
| Java / Maven Wrapper | 17 / 3.8.8 |
| Целевая интеграционная СУБД | PostgreSQL 16 |

Точные refs и происхождение данных: [BASELINE.md](BASELINE.md).
Документация добавлена после публикации; её commit не заменяет исходный SHA
Maven release, а существующий тег остаётся неизменным.

## Состав Maven release

Опубликованы **24 runtime-артефакта + 13 supporting POM = 37 координат**.
Consumer-facing `org.camunda.bpm:camunda-bom:7.24.0-unibpm.1` управляет ровно
24 runtime-координатами. Parent/BOM POM обеспечивают разрешение зависимостей,
но не расширяют runtime scope.

Поддерживаются Engine, Spring Framework 6, Spring Boot starters, Jakarta REST,
BPMN/XML/CMMN/DMN Model API, DMN/JUEL/FEEL, Commons, Jakarta Webapps и Spin JSON.
Webapps включают `camunda-webapp-jakarta:jar:classes` и
`camunda-webapp-webjar`; основной WAR не публикуется.

Авторитетные списки: [allowlist](../../../ci/maven-publication-allowlist.txt),
[BOM](../../../bom/camunda-bom/pom.xml) и
[publication scope](../../PUBLICATION-SCOPE.md).

## Исключённый supported scope

Исходное дерево импортированных модулей физически не удалено. В поддерживаемый
BOM и публикацию не входят Connect, CDI, Java EE/EJB, WildFly/JBoss,
standalone-дистрибутив Tomcat, Camunda Run, Quarkus, legacy Javax REST/Webapps,
официальные standalone External Task clients, Spin XML/all-formats,
QA/examples/test utilities и Enterprise Edition artifacts.

Это не исключает server-side External Tasks из Engine и не удаляет embedded
Tomcat из сторонних зависимостей Spring Boot. Наличие модуля в build/test
reactor не означает разрешение на публикацию. Основание:
[ADR-8037](../../ADR-8037-MODULE-SCOPE.md).

## Совместимость

Релиз не вносит намеренных изменений в `org.camunda.*` packages,
BPMN/XML namespaces, REST contracts, схему `ACT_*` и функциональное поведение
движка. Сравнение upstream и release source не выявило изменений production
Java-файлов `src/main`. Third-party версии этим релизом не обновлялись.

Compatibility guards контролируют исходные ресурсы БД, packages, namespaces,
REST и сохранность модулей. Они не заменяют проверку фактической схемы и
конфигурации конкретной dev/stage БД. PostgreSQL 16 — целевой CI service;
результат его job и evidence окружений следует рассматривать раздельно.

## CI / quality

В release CI настроены Maven `clean verify` с тестами, интеграционная проверка
на PostgreSQL 16, Checkstyle для Java diff fork, compatibility guards и
negative controls, fresh-cache consumer, CycloneDX SBOM, license checks,
OSV dependency scan и контролируемая Maven publication.

Сохранённый pre-release reactor report от 2026-08-11 содержит 21 603 теста,
0 failures, 0 errors и 108 условных skips; отдельный fresh-consumer report
фиксирует успешное разрешение 37 координат из изолированного staging repository.
Это не результаты повторного запуска на release tag и не smoke реального
UniBPM-приложения. Источники и CI jobs перечислены в
[RELEASE-EVIDENCE.md](RELEASE-EVIDENCE.md).

SBOM описывает **FORK PUBLICATION DEPENDENCY-EXPOSURE**: synthetic consumer
и зависимости публикуемого scope, а не фактически развёрнутый Jib-образ.
OSV-Scanner 2.4.0 использует политику `REPORT_ONLY_FOR_FINDINGS`; ошибки
scanner, integrity, входных данных и сети останавливают job.

## Maven publication

Версия `7.24.0-unibpm.1` опубликована во внутреннем Maven-реестре из коммита
`92dc17a3bf58e04820ee26de1289aaf4130e8b12`. Отчёты публикации фиксируют
37 координат и время `2026-08-14T12:20:46Z`. Контрольные суммы и данные исходной
ревизии приведены в [описании выпуска](BASELINE.md).

## UniBPM validation

Владелец сообщил о выполнении локального Maven resolution, сборки UniBPM Engine,
локального Jib build, application smoke, dev и stage validation. Полных
сохранённых протоколов, однозначной привязки к deployed consumer SHA и
image digest для формального acceptance в проверенных материалах нет.

Доступный Git consumer подтверждает настройку fork version/repository, а
pre-release fresh-consumer report — изолированное разрешение Maven closure.
Это не основание присваивать всем проверкам реального приложения `PASS`.
Результаты, ограничения и обязательные поля владельца:
[DEV-STAGE-SMOKE.md](DEV-STAGE-SMOKE.md). Формальное закрытие GitLab Release
требует дополнить эти evidence.

## Known follow-up

Релиз не заявляет устранение всех CVE. Findings первого dependency scan
необходимо сохранить вместе с релизом; обновления third-party dependencies
выполняются отдельным контролируемым изменением с проверкой совместимости.
Проверка безопасности фактического consumer image также не заменяется fork SBOM.
