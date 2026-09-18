# Оценка перехода UniBPM на Spring Boot 4

Дата проверки: 2026-09-17. Статус: исследование и изолированный прототип;
production POM, runtime-исходники и правила публикации не изменены.

## Вывод

Переход технически реалистичен. Для начального прототипа достаточно адаптации
шести Java-классов starter/REST и отдельного набора зависимостей Boot 4.
141 исходный файл интеграции скомпилирован на Java 17 / Boot 4.0.8 / Framework
7.0.9. В изолированном приложении проверены запуск движка, Spin JSON,
транзакционный rollback, завершение задачи с историей, REST и Actuator.

Это не готовая миграция всего форка: прототип использует ранее собранные
fork JAR и сгенерированные Jakarta-исходники, объединяет несколько модулей
в один Maven-проект и работает на H2. Он не проверяет публикацию новых
артефактов, чистую reactor-сборку или production-приложение UniBPM.

Основная оставшаяся работа — Maven-модули и dependency management,
интеграционные тесты, правила публикации и consumer-приложение.

Ветка исследования: `feature/spring-boot-4-assessment`, создана от локальной
`development` на `ab65b56a680956f0bfcc141decbfd6ded055e812`.
Локальный `origin/development` указывает на тот же commit. Обновить его с
`scm.reunico.com` не удалось из-за отсутствия HTTPS-учётных данных; актуальность
ветки на сервере этим исследованием не подтверждена.

## Что действительно доступно публично

| Источник | Подтверждённое содержание | Как использовать |
| --- | --- | --- |
| [Camunda EE: patch-level guide](https://docs.camunda.org/manual/7.24/update/patch-level/) | В 7.24.3 описаны отдельные Boot 4 starters; в 7.24.6 — Spring-интеграция, собранная на Framework 7 с поддержкой 6/7 | Ориентир по поведению и координатам, не источник полученного EE-кода |
| [CIB seven PR #287](https://github.com/cibseven/cibseven/pull/287) | Добавляет отдельные Boot 4 modules и Run4; merge `0b7235355bd91dcfb7064c562561da1cdfdd9144` | Основной донор структуры отдельных модулей |
| [CIB seven v2.2.0](https://github.com/cibseven/cibseven/tree/834a9874760de8a0107f7c1b32806e37f17fb017) | Release snapshot на `834a9874760de8a0107f7c1b32806e37f17fb017` | Точный снимок для сравнения исходников |
| [Operaton 2.0 release notes](https://docs.operaton.org/docs/documentation/reference/release-notes/2_0/) и [исходники v2.0.0](https://github.com/operaton/operaton/tree/8757299284149e9cb93954b950170abdc5383a62) | Boot 4 / Framework 7; отказ от Boot 3 | Дополнительный ориентир по зависимостям и тестам |

Подтверждённой утечки исходников Camunda EE не найдено. Исследованные
реализации CIB seven и Operaton опубликованы как open source под Apache 2.0.
Они загружены по публичным URL без GitHub-аккаунта. При переносе кода нужно
сохранить применимые copyright/NOTICE и указать происхождение изменений.

Operaton PR #1683 закрыт без merge; его нельзя считать завершённым портом.
Выводы по Operaton здесь основаны на release snapshot v2.0.0.

## Что переносить из CIB seven

PR #287 затрагивает 160 файлов. Большая часть относится к отсутствующему
в поддерживаемом runtime UniBPM дистрибутиву Run4.

| Область PR | Файлов | Решение для UniBPM |
| --- | ---: | --- |
| `distro/run4` | 112 | Исключить: UniBPM собирает собственное Boot-приложение |
| Boot 4 starter, REST, Webapp, Webapp core, test helper и root POM | 26 | Адаптировать структуру; Webapp-код и тесты сверять отдельно |
| Boot 4 security starter | 10 | Не включать в текущий scope; security потребителя проверить отдельно |
| Boot 4 External Task client | 3 | Исключить из поддерживаемой публикации |
| `engine-spring/core-7` и aggregator | 2 | Использовать подход повторной сборки общих исходников |
| Общие root/parent/BOM POM | 3 | Перенести нужные настройки в существующий ограниченный BOM |
| `distro/webjar/pom.xml` | 1 | Отдельно проверить упаковку `securityFilterRules.json` |
| Изменения тестов прежних starters | 3 | Не переносить автоматически; часть привязана к UI CIB seven |

### Spring engine

Все **43 Java-файла** `engine-spring/core/src/main/java` совпадают с CIB seven
v2.2.0 побайтово после единственной замены `org.cibseven` → `org.camunda`.
Пути сопоставлены заменой `org/cibseven` → `org/camunda`. Форматирование,
комментарии и прочий текст при сравнении не нормализовались.

У CIB seven `engine-spring/core-7` содержит POM, который повторно использует
общие исходники, преобразует Javax → Jakarta и собирает их с Framework 7 /
Jakarta EE 11. Аналогичный механизм уже есть в нашем `core-6`.
Это сильное основание для повторного использования кода, но не доказательство
всей runtime-совместимости. В тестах `core-7` отдельно адаптировать Hibernate/JPA;
у донора используется Hibernate 7 вместо нашей прежней тестовой зависимости.

### Шесть изменений production Java в прототипе

В таблице `…` означает `src/main/java/org/camunda/bpm/spring/boot/starter`;
все пути относительно `spring-boot-starter/`. В отдельной Boot 4 линии
их следует разместить как overrides общих исходников, сохранив Boot 3 сборку.

| Файл | Изменение |
| --- | --- |
| `starter/…/CamundaBpmAutoConfiguration.java` | Удалить import старого Hibernate auto-configuration; использовать `@AutoConfigureAfter(name = "org.springframework.boot.hibernate.autoconfigure.HibernateJpaAutoConfiguration")` |
| `starter/…/CamundaBpmActuatorConfiguration.java` | `HealthIndicator`: `org.springframework.boot.actuate.health` → `org.springframework.boot.health.contributor` |
| `starter/…/actuator/JobExecutorHealthIndicator.java` | Тот же перенос `AbstractHealthIndicator` и `Health.Builder` |
| `starter/…/actuator/ProcessEngineHealthIndicator.java` | Тот же перенос health API |
| `starter-rest/…/rest/CamundaBpmRestInitializer.java` | `JerseyApplicationPath` → `org.springframework.boot.jersey.autoconfigure` |
| `starter-rest/…/rest/CamundaBpmRestJerseyAutoConfiguration.java` | `JerseyApplicationPath` и `JerseyAutoConfiguration` → `org.springframework.boot.jersey.autoconfigure` |

Это минимальный проверенный набор изменений Java для выбранного прототипа,
а не утверждение, что для полной миграции достаточно шести файлов.

### Webapps

Не переносить `CamundaBpmWebappAutoConfiguration` CIB seven целиком:
он связан с `SevenWebclientContext`, `BaseService` и собственным webclient.
Наша конфигурация не использует `WebMvcRegistrations`, перенос которого
потребовался донору. В прототипе наши main-исходники Webapp оставлены прежними.
Внешний артефакт `cibseven-webclient-web-spring-boot-4` нам не нужен.

Изменение `distro/webjar/pom.xml` у донора отделяет перенос
`securityFilterRules.json` от операций, отключаемых `skip.frontend.build`.
В нашем POM они пока находятся в одном отключаемом execution. Это отдельная
проверка упаковки: наличие правил надо проверять в итоговом JAR для обоих
режимов frontend build. Не копировать связанные с CIB пути нового UI.

## Предлагаемая структура реализации

Для первого перехода предпочтительна отдельная Boot 4 линия с сохранением
Boot 3. Это рекомендация исследования, пока не изменение принятого scope.

Новые POM:

- `engine-spring/core-7/pom.xml`;
- `spring-boot-4-starter/pom.xml`;
- `spring-boot-4-starter/starter/pom.xml`;
- `spring-boot-4-starter/starter-rest/pom.xml`;
- `spring-boot-4-starter/starter-webapp-core/pom.xml`;
- `spring-boot-4-starter/starter-webapp/pom.xml`;
- `spring-boot-4-starter/starter-test/pom.xml` — только для сборки/тестов.

Предлагаемые новые runtime-координаты: `camunda-engine-spring-7` и четыре
starters с именами `camunda-bpm-spring-boot-starter-4`, `…-4-rest`,
`…-4-webapp`, `…-4-webapp-core`. Имена требуется последовательно закрепить
в POM, BOM и manifest; у разных доноров порядок суффиксов отличается.

При переиспользовании остальных артефактов ожидаемая публикация расширится
с 24 до 29 runtime-координат и с 13 до 14 supporting POM, всего до 43.
Это проектный расчёт: окончательную closure надо подтвердить чистым consumer
resolution. Test helper не должен становиться транзитивной runtime-зависимостью.
Boot 3 и Boot 4 starters содержат одинаковые Java packages/classes и должны
использоваться в разных classpath потребителей.

### Зависимости

Начальная проверенная цель — Boot **4.0.8**, Framework **7.0.9** из его BOM,
Java **17.0.20**. Это выбранная линия проверки, не заявление о новейшем релизе:
публичный Maven metadata также содержит Boot 4.1.1. Переход на 4.1 следует
проверять отдельно. Версии донора нельзя механически копировать.

Нужны явные Boot 4 модули для JDBC, Jersey, MVC и health; прежнего набора
транзитивных зависимостей Boot 3 недостаточно. Временный POM включает
`spring-boot-starter-jdbc`, `spring-boot-starter-webmvc`,
`spring-boot-starter-jersey`, `spring-boot-starter-actuator`, `spring-orm`.
Проверить также core-only consumer без web/JPA/Actuator.

На первом этапе сохранить Jackson 2 для Spin/REST, подключив
`spring-boot-jackson2`. В прототипе Jackson 2.21.5 работает рядом с Jackson
3.1.5 из Boot MVC; это отдельные пакеты. Это не подтверждает совместимость
всех пользовательских ObjectMapper, DTO и serializer customizers.
Заменять imports Spin на Jackson 3 в этот порт не требуется.

В выбранном classpath также разрешились Tomcat 11.0.24, Jersey 4.0.2,
Jakarta Persistence 3.2.0 и H2 2.4.240. Нужно явно проверять effective POM
и dependency tree: наши локализованные каталоги зависимостей и Jakarta EE 10
BOM могут перекрыть Boot 4 baseline. У CIB seven есть отдельный override
`spring-context` против подобного конфликта. Для UniBPM лучше закрепить
проверку согласованного Framework 7 classpath, сохранив Framework 6 в Boot 3.

Модульную структуру и переносы API объясняет
[официальный Boot 4 migration guide](https://github.com/spring-projects/spring-boot/wiki/Spring-Boot-4.0-Migration-Guide).

### Правила форка и CI

Потребуется новое архитектурное решение к `ADR-8037-MODULE-SCOPE.md`.
Текущий первый релиз намеренно сохраняет версии зависимостей Camunda 7.24.0.
`verify_third_party()` в `scripts/lib/fork_release.py` сравнивает все сторонние
версии с неизменяемым `upstream/7.24` и отклонит такую миграцию.

Для реализации следует:

1. Добавить новые modules в aggregators и управление версиями в parent;
   не возвращать зависимость от непубликуемого общего internal-dependencies BOM.
2. Расширить `bom/camunda-bom/pom.xml`, `ci/maven-publication-allowlist.txt`,
   `ci/maven-verify-roots.txt` и точные списки/closure в `scripts/lib/fork_release.py`.
3. Заменить абсолютный запрет обновлений на точный проверяемый перечень
   изменений для Boot 4. Не отключать gate и не двигать `upstream/7.24`.
4. Обновить проверки manifest и `scripts/test-publication-consumer.sh`,
   где зашито 37 координат; проверять отдельно Boot 3 и Boot 4 consumers.
5. Выпустить новую версию fork artifacts вместо перезаписи уже выпущенной
   `7.24.0-unibpm.1`; проверить сборку Jib-приложения в consumer-репозитории.

## Проверки перед заявлением о поддержке

Текущий `test-publication-consumer.sh` проверяет публикацию и разрешение
зависимостей. Он создаёт POM, но не приложение/Java-тесты запуска; выполнение
Maven `test` в нём само по себе не доказывает runtime-совместимость.

Необходимая последовательность:

1. Собрать реальные новые модули с пустым Maven cache и сформировать
   публикацию только по allowlist; исключить смешанный Framework 6/7 classpath.
2. Адаптировать существующие core/starter/REST/Webapp tests под новые Boot
   test-модули и imports. JUnit 4 можно временно сохранить через Vintage;
   CIB seven делает это, массовый перевод всех тестов не является условием порта.
3. Проверить JDBC без JPA, JPA/Hibernate, commit/rollback/REQUIRES_NEW,
   job executor, async continuations, timers, retries и history cleanup.
4. Прогнать обязательные PostgreSQL 16 integration tests и тест обновления
   существующей БД с данными; H2-прототип это не заменяет.
5. Проверить REST contracts, даты/ошибки/JSON, Spin и сохранённые переменные,
   DMN/FEEL, регистрацию process applications и shutdown.
6. Проверить вход и действия в Cockpit/Admin/Tasklist, CSRF, cookies,
   фильтры, плагины, context path и упаковку статических ресурсов.
7. Запустить реальный consumer с его Spring Security, настройками и Jib-образом;
   выполнить регрессию Boot 3 и проверить процедуру возврата предыдущего образа.

Сам порт Spring-интеграции не требует изменения BPMN namespaces или SQL schema;
в прототипе ресурсы движка не менялись. Совместимость существующей production-БД
остаётся отдельным критерием приёмки.

## Доказательства и границы прототипа

Машиночитаемая фиксация исходников, SHA-256, зависимостей и результатов:
[`research/spring-boot-4-evidence.json`](research/spring-boot-4-evidence.json).

Прототип использует сгенерированные Jakarta-файлы из
`engine-spring/core-6/target/generated-sources/java` и main-исходники трёх
starters: core, REST, Webapp core. Ресурсы auto-configuration объединены.
Fork JAR взяты из существующего локального Maven cache только для чтения;
новые загрузки и результаты записаны в отдельный временный Maven repository.
Не выполнялась чистая пересборка этих ранее созданных fork JAR.

Для компиляции optional Connect API использован upstream
`camunda-engine-plugin-connect:7.24.0` со scope `provided`, так как fork-вариант
не был установлен локально. В runtime classpath Connect отсутствует;
его поддержка не проверялась и не предлагается. Devtools также исключён из
runtime. В итоговых модулях нужно сохранить принятую политику optional metadata.

База прототипа — новая H2 в памяти, сервер слушает только `127.0.0.1`
на случайном порту. Job executor выключен. PostgreSQL, JPA, авторизация,
фоновые задания, нагрузка и полный UI в браузере не проверялись.

Итоговый runtime smoke завершился с exit code 0. `/engine-rest/engine`,
`/engine-rest/version` и `/actuator/health` вернули HTTP 200; health — `UP`.
Три входных URL Admin/Cockpit/Tasklist перенаправились на
`/camunda/app/admin/default/setup/` и вернули HTML настройки с HTTP 200.
Это подтверждает обработку Webapp-запросов и выдачу setup-страницы, но не
прохождение входа или работу самих Cockpit/Tasklist.
