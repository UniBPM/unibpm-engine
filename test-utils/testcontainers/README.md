# Usage of the Testcontainers wrapper

1. Set `postgresql.container.image` in a [`testcontainers.properties`](./src/test/resources/testcontainers.properties) file in your test resources directory to override the default `postgres` Docker image.
1. Use a JDBC URL such as `jdbc:tc:campostgresql:13.2:///process-engine`. See the [Testcontainers JDBC documentation](https://www.testcontainers.org/modules/databases/jdbc/).
