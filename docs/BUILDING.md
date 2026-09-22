# Локальная сборка и запуск Camunda BPM Run

Этот репозиторий собирает самостоятельный Camunda BPM Run на Spring Boot 4.
Отдельное приложение UniBPM Engine, его база, Keycloak и Docker для локального
запуска не нужны. В дистрибутив входят REST API, Cockpit, Tasklist, Admin,
пример Invoice и необязательная интеграция OAuth2.

## Требования

- JDK **17**, выбранный через `JAVA_HOME` и `PATH`.
- Git, Python 3, Bash; для Windows используйте Git Bash или WSL при сборке.
- Доступ к Maven-репозиториям, npm registry и загрузке Node.js.
- Для распаковки — `unzip` или `tar`.

Maven **3.8.8** запускается через включённый в репозиторий `mvnw`. Node.js и npm
для сборки Webapp устанавливает Maven-плагин. Отдельный системный Maven не нужен.
Все команды сборки ниже выполняются из корня этого checkout.

Пример выбора JDK в macOS:

```bash
export JAVA_HOME=$(/usr/libexec/java_home -v 17)
export PATH="$JAVA_HOME/bin:$PATH"
./scripts/verify-build-toolchain.sh
```

В Linux укажите путь к установленному JDK 17 в `JAVA_HOME` и аналогично обновите
`PATH`. Первая сборка скачивает зависимости и собирает frontend; она занимает
существенно больше времени, чем последующие.

## Собрать Run из исходников

```bash
./scripts/build-camunda-run.sh
```

Скрипт собирает Run 4 и необходимые модули движка, стартеров и Webapp из этого
checkout, выполняет их тесты и создаёт два одинаковых по содержимому архива:

```text
distro/run-4/distro/target/camunda-bpm-run-4-7.24.0-unibpm.2.zip
distro/run-4/distro/target/camunda-bpm-run-4-7.24.0-unibpm.2.tar.gz
```

Версия в имени совпадает с версией корневого POM. Скрипт печатает фактические
пути после сборки. Maven-публикация форка для этой команды не требуется:
собственные модули разрешаются внутри Maven reactor. Команда ничего не
публикует в Registry и не меняет развёрнутые приложения.

При повторной локальной сборке можно пропустить выполнение тестов:

```bash
./scripts/build-camunda-run.sh -DskipTests
```

Для приёмки изменений и CI используйте обычный запуск с тестами.

## Запустить и открыть Webapp

Распакуйте архив в отдельную папку вне каталогов `target`, чтобы следующая
команда `clean` не удалила локальную базу вместе со сборочными файлами:

```bash
mkdir -p "$HOME/camunda-run-local"
unzip distro/run-4/distro/target/camunda-bpm-run-4-7.24.0-unibpm.2.zip \
  -d "$HOME/camunda-run-local"
cd "$HOME/camunda-run-local"
./start.sh --webapps --rest
```

В Windows после распаковки выполните `start.bat --webapps --rest`.
Дождитесь сообщения `Started CamundaBpmRun` в терминале.

| Интерфейс | Адрес |
| --- | --- |
| Стартовая страница | http://localhost:8080/camunda/ |
| Cockpit | http://localhost:8080/camunda/app/cockpit/default/ |
| Tasklist | http://localhost:8080/camunda/app/tasklist/default/ |
| Admin | http://localhost:8080/camunda/app/admin/default/ |
| Проверка REST API | http://localhost:8080/engine-rest/engine |

Локальная учётная запись: **`demo` / `demo`**. По умолчанию сервер слушает
только `127.0.0.1`; используется файловая H2 в `camunda-h2-default` относительно
папки запуска. Процессы, пользователи и задачи сохраняются после остановки.
REST в локальной конфигурации не требует аутентификации.

Остановка при запуске в терминале — **Ctrl+C**. Для фонового запуска:

```bash
./start.sh --webapps --rest --detached
./shutdown.sh
```

Если порт занят, выберите другой:

```bash
SERVER_PORT=8085 ./start.sh --webapps --rest
```

Для Invoice-примера добавьте `--example`. Для запуска только REST или только
Webapp оставьте соответствующий флаг. OAuth2 включается явно флагом `--oauth2`
после настройки провайдера и регистрации клиента.

## Свой проект и конфигурация

- `configuration/default.yml` — локальные настройки сервера, движка и БД.
- `configuration/resources` — BPMN, DMN и другие ресурсы для автоматического
  deployment при запуске.
- `configuration/userlib` — JDBC-драйверы, Java delegates и плагины проекта.
- `configuration/production.yml` — исходный шаблон настроек Run, выбираемый
  флагом `--production`. Перед использованием замените тестовый сертификат,
  H2 и параметры доступа на настройки проекта.

Настройки приложения можно переопределять переменными окружения Spring Boot.
Например, для PostgreSQL положите JDBC-драйвер в `configuration/userlib` и
задайте `SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_DRIVER_CLASS_NAME`,
`SPRING_DATASOURCE_USERNAME` и `SPRING_DATASOURCE_PASSWORD`.
Для доступа к REST с проверкой учётных данных включите
`CAMUNDA_BPM_RUN_AUTH_ENABLED=true`; для контроля прав движка —
`CAMUNDA_BPM_AUTHORIZATION_ENABLED=true`.

Перед доступом других пользователей настройте собственные учётные записи,
аутентификацию, базу и адрес прослушивания. Демо-конфигурация предназначена для
локального знакомства. Пользовательские JAR должны быть совместимы с Java 17,
Spring 7 и Jakarta; библиотеки Spring Boot 3 в `userlib` добавлять нельзя.

## Что именно поддерживается

Новая сборка находится в `distro/run-4` и переиспользует исходники Run и
OAuth2-интеграции из сохранённых модулей. Старое дерево `distro/run` остаётся
исходной линией Boot 3. Локальная команда выше собирает именно **Run 4**.

Run распространяется как ZIP/TAR.GZ. Его сборка и проверка входят в CI;
архив можно скачать из артефактов pipeline. Существующие 43 Maven-координаты
для встраивания движка публикуются отдельно: добавление Run не превращает
его внутренние модули в публичные Maven-зависимости.
