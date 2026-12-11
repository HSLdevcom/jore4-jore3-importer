package fi.hsl.jore.importer.feature.jore4.repository;

import static fi.hsl.jore.jore4.jooq.network.Tables.INFRASTRUCTURE_LINK_ALONG_ROUTE;
import static org.assertj.db.api.Assertions.assertThat;

import fi.hsl.jore.importer.IntTest;
import fi.hsl.jore.importer.feature.jore4.entity.Jore4RouteGeometry;
import fi.hsl.jore.importer.feature.jore4.entity.Jore4RouteInfrastructureLink;
import fi.hsl.jore.importer.feature.jore4.entity.VehicleMode;
import java.util.List;
import java.util.UUID;
import javax.sql.DataSource;
import org.assertj.db.type.AssertDbConnection;
import org.assertj.db.type.AssertDbConnectionFactory;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.context.jdbc.SqlConfig;

@IntTest
class Jore4RouteGeometryRepositoryTest {

    private final Jore4RouteGeometryRepository repository;
    private final AssertDbConnection connection;

    @Autowired
    Jore4RouteGeometryRepositoryTest(
            @Qualifier("jore4DataSource") final DataSource targetDataSource,
            final Jore4RouteGeometryRepository repository) {
        this.repository = repository;
        this.connection = AssertDbConnectionFactory.of(targetDataSource).create();
    }

    @Nested
    @DisplayName("insert route geometries into the database")
    @Sql(
            scripts = {
                "/sql/jore4/drop_tables.sql",
                "/sql/jore4/populate_infrastructure_links.sql",
                "/sql/jore4/populate_timing_places.sql",
                "/sql/jore4/populate_scheduled_stop_points.sql",
                "/sql/jore4/populate_lines.sql",
                "/sql/jore4/populate_routes_without_infrastructure_links.sql"
            },
            config = @SqlConfig(dataSource = "jore4DataSource", transactionManager = "jore4TransactionManager"))
    class Insert {

        @Nested
        @DisplayName("When no route geometries are given as argument")
        class WhenNoRouteGeometriesAreGivenAsArgument {

            @Test
            @DisplayName("Shouldn't insert any rows into the target table")
            void shouldNotInsertAnyRowsIntoTargetTable() {
                repository.insert(List.of());
                assertThat(connection
                                .table("network.infrastructure_link_along_route")
                                .build())
                        .isEmpty();
            }
        }

        @Nested
        @DisplayName("When one route geometry is given as argument")
        class WhenOneRouteGeometryIsGivenAsArgument {

            private final UUID ROUTE_ID = UUID.fromString("5bfa9a65-c80f-4af8-be95-8370cb12df50");
            private final UUID INFRASTRUCTURE_LINK_ID = UUID.fromString("554c63e6-87b2-4dc8-a032-b6b0e2607696");
            private static final String INFRASTRUCTURE_LINK_EXT_ID = "133202";
            private static final boolean INFRASTRUCTURE_LINK_IS_TRAVERSAL_FORWARDS = true;
            private static final int INFRASTRUCTURE_LINK_SEQUENCE = 0;
            private static final String INFRASTRUCTURE_LINK_SOURCE = "digiroad_r_mml";

            private Jore4RouteGeometry input;

            @BeforeEach
            void createInput() {
                final List<Jore4RouteInfrastructureLink> infrastructureLinks = List.of(Jore4RouteInfrastructureLink.of(
                        INFRASTRUCTURE_LINK_SOURCE,
                        INFRASTRUCTURE_LINK_EXT_ID,
                        INFRASTRUCTURE_LINK_SEQUENCE,
                        INFRASTRUCTURE_LINK_IS_TRAVERSAL_FORWARDS));
                input = Jore4RouteGeometry.of(ROUTE_ID, infrastructureLinks, VehicleMode.BUS);
            }

            @Test
            @DisplayName("Should insert one row into the target table")
            void shouldInsertOneRowIntoTargetTable() {
                repository.insert(List.of(input));
                assertThat(connection
                                .table("network.infrastructure_link_along_route")
                                .build())
                        .hasNumberOfRows(1);
            }

            @Test
            @DisplayName("Should save a new route infrastructure link with the correct route id")
            void shouldSaveNewRouteInfrastructureLinkWithCorrectRouteId() {
                repository.insert(List.of(input));
                assertThat(connection
                                .table("network.infrastructure_link_along_route")
                                .build())
                        .row()
                        .value(INFRASTRUCTURE_LINK_ALONG_ROUTE.ROUTE_ID.getName())
                        .isEqualTo(ROUTE_ID);
            }

            @Test
            @DisplayName("Should save a new route infrastructure link with the correct infrastructure link id")
            void shouldSaveNewRouteInfrastructureLinkWithCorrectInfrastructureLinkId() {
                repository.insert(List.of(input));
                assertThat(connection
                                .table("network.infrastructure_link_along_route")
                                .build())
                        .row()
                        .value(INFRASTRUCTURE_LINK_ALONG_ROUTE.INFRASTRUCTURE_LINK_ID.getName())
                        .isEqualTo(INFRASTRUCTURE_LINK_ID);
            }

            @Test
            @DisplayName("Should save a new route infrastructure link with the correct infrastructure link sequence")
            void shouldSaveNewRouteInfrastructureLinkWithCorrectInfrastructureLinkSequence() {
                repository.insert(List.of(input));
                assertThat(connection
                                .table("network.infrastructure_link_along_route")
                                .build())
                        .row()
                        .value(INFRASTRUCTURE_LINK_ALONG_ROUTE.INFRASTRUCTURE_LINK_SEQUENCE.getName())
                        .isEqualTo(INFRASTRUCTURE_LINK_SEQUENCE);
            }

            @Test
            @DisplayName("Should save a new route infrastructure link with correct traversal direction")
            void shouldSaveNewRouteInfrastructureLinkWithCorrectTraversalDirection() {
                repository.insert(List.of(input));
                assertThat(connection
                                .table("network.infrastructure_link_along_route")
                                .build())
                        .row()
                        .value(INFRASTRUCTURE_LINK_ALONG_ROUTE.IS_TRAVERSAL_FORWARDS.getName())
                        .isEqualTo(INFRASTRUCTURE_LINK_IS_TRAVERSAL_FORWARDS);
            }

            @Test
            @DisplayName("Should skip an infrastructure link that doesn't allow the vehicle mode of the route")
            void shouldSkipInfrastructureLinkThatDoesNotAllowVehicleModeOfRoute() {
                final Jore4RouteGeometry tramGeometryOnBusLink =
                        Jore4RouteGeometry.of(ROUTE_ID, input.infrastructureLinks(), VehicleMode.TRAM);

                repository.insert(List.of(tramGeometryOnBusLink));

                assertThat(connection
                                .table("network.infrastructure_link_along_route")
                                .build())
                        .isEmpty();
            }

            @Test
            @DisplayName("Should skip an infrastructure link that cannot be found")
            void shouldSkipInfrastructureLinkThatCannotBeFound() {
                final Jore4RouteGeometry geometryWithUnknownInfrastructureLink = Jore4RouteGeometry.of(
                        ROUTE_ID,
                        List.of(Jore4RouteInfrastructureLink.of(
                                INFRASTRUCTURE_LINK_SOURCE,
                                "unknown-external-link-id",
                                INFRASTRUCTURE_LINK_SEQUENCE,
                                INFRASTRUCTURE_LINK_IS_TRAVERSAL_FORWARDS)),
                        VehicleMode.BUS);

                repository.insert(List.of(geometryWithUnknownInfrastructureLink));

                assertThat(connection
                                .table("network.infrastructure_link_along_route")
                                .build())
                        .isEmpty();
            }
        }
    }
}
