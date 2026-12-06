package io.github.amirhossien.tarazium.business;

import java.sql.DriverManager;

import org.junit.jupiter.api.Test;
import org.testcontainers.postgresql.PostgreSQLContainer;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class PostgreSqlIT {

    @Test
    void given_postgresql_container_when_record_is_inserted_then_jdbc_can_read_it() throws Exception {
        try (var postgres = new PostgreSQLContainer("postgres:17.12")) {
            postgres.start();

            try (var connection = DriverManager.getConnection(
                     postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
                 var statement = connection.createStatement()) {
                statement.execute("CREATE TABLE smoke_test (id integer primary key, label text not null)");
                assertEquals(1, statement.executeUpdate("INSERT INTO smoke_test VALUES (1, 'tarazium')"));

                try (var rows = statement.executeQuery("SELECT label FROM smoke_test WHERE id = 1")) {
                    assertTrue(rows.next());
                    assertEquals("tarazium", rows.getString("label"));
                }
            }
        }
    }
}
