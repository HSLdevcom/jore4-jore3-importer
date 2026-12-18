package fi.hsl.jore.importer.feature.jore4.repository;

import static fi.hsl.jore.jore4.jooq.infrastructure_network.Tables.INFRASTRUCTURE_LINK;
import static fi.hsl.jore.jore4.jooq.infrastructure_network.Tables.VEHICLE_SUBMODE_ON_INFRASTRUCTURE_LINK;
import static fi.hsl.jore.jore4.jooq.network.Tables.INFRASTRUCTURE_LINK_ALONG_ROUTE;

import fi.hsl.jore.importer.feature.jore4.entity.Jore4RouteGeometry;
import fi.hsl.jore.importer.feature.jore4.entity.Jore4RouteInfrastructureLink;
import java.util.Optional;
import java.util.UUID;
import org.jooq.BatchBindStep;
import org.jooq.DSLContext;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Repository;

@Repository
public class Jore4RouteGeometryRepository implements IJore4RouteGeometryRepository {
    private static final Logger LOGGER = LoggerFactory.getLogger(Jore4RouteGeometryRepository.class);

    private final DSLContext db;

    @Autowired
    Jore4RouteGeometryRepository(@Qualifier("jore4Dsl") final DSLContext db) {
        this.db = db;
    }

    @Override
    public void insert(final Iterable<? extends Jore4RouteGeometry> routeGeometries) {
        BatchBindStep batch = db.batch(db.insertInto(
                        INFRASTRUCTURE_LINK_ALONG_ROUTE,
                        INFRASTRUCTURE_LINK_ALONG_ROUTE.INFRASTRUCTURE_LINK_ID,
                        INFRASTRUCTURE_LINK_ALONG_ROUTE.ROUTE_ID,
                        INFRASTRUCTURE_LINK_ALONG_ROUTE.INFRASTRUCTURE_LINK_SEQUENCE,
                        INFRASTRUCTURE_LINK_ALONG_ROUTE.IS_TRAVERSAL_FORWARDS)
                .values((UUID) null, null, null, null));

        for (final Jore4RouteGeometry routeGeometry : routeGeometries) {
            final Optional<String> vehicleSubmode = routeGeometry.vehicleMode().vehicleSubmode();
            if (vehicleSubmode.isEmpty()) {
                LOGGER.error(
                        "Skipping route geometry because its vehicle mode is not supported: routeId={}, vehicleMode={}",
                        routeGeometry.routeId(),
                        routeGeometry.vehicleMode().getValue());
                continue;
            }

            for (final Jore4RouteInfrastructureLink infrastructureLink : routeGeometry.infrastructureLinks()) {
                // Only infrastructure links that allow the vehicle mode of the route are accepted, so that
                // e.g. a tram route is never bound to a bus-only road link.
                final UUID infrastructureLinkId = db.select(INFRASTRUCTURE_LINK.INFRASTRUCTURE_LINK_ID)
                        .from(INFRASTRUCTURE_LINK)
                        .join(VEHICLE_SUBMODE_ON_INFRASTRUCTURE_LINK)
                        .on(VEHICLE_SUBMODE_ON_INFRASTRUCTURE_LINK.INFRASTRUCTURE_LINK_ID.eq(
                                INFRASTRUCTURE_LINK.INFRASTRUCTURE_LINK_ID))
                        .where(
                                INFRASTRUCTURE_LINK.EXTERNAL_LINK_SOURCE.eq(
                                        infrastructureLink.infrastructureLinkSource()),
                                INFRASTRUCTURE_LINK.EXTERNAL_LINK_ID.eq(infrastructureLink.infrastructureLinkExtId()),
                                VEHICLE_SUBMODE_ON_INFRASTRUCTURE_LINK.VEHICLE_SUBMODE.eq(vehicleSubmode.get()))
                        .fetchOneInto(UUID.class);

                if (infrastructureLinkId == null) {
                    LOGGER.error(
                            "Skipping route infrastructure link because no infrastructure link with a matching vehicle submode was found: externalLinkSource={}, externalLinkId={}, vehicleSubmode={}",
                            infrastructureLink.infrastructureLinkSource(),
                            infrastructureLink.infrastructureLinkExtId(),
                            vehicleSubmode.get());
                    continue;
                }

                batch = batch.bind(
                        infrastructureLinkId,
                        routeGeometry.routeId(),
                        infrastructureLink.infrastructureLinkSequence(),
                        infrastructureLink.isTraversalForwards());
            }
        }

        if (batch.size() > 0) {
            batch.execute();
        }
    }
}
