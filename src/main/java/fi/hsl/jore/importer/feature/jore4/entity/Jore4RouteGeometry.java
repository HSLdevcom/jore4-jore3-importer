package fi.hsl.jore.importer.feature.jore4.entity;

import java.util.List;
import java.util.UUID;
import org.immutables.value.Value;

/** Contains all infrastructure links of a route. */
@Value.Immutable
public interface Jore4RouteGeometry {

    UUID routeId();

    List<Jore4RouteInfrastructureLink> infrastructureLinks();

    /** The vehicle mode of the route. Only infrastructure links that allow this vehicle mode are used. */
    VehicleMode vehicleMode();

    static Jore4RouteGeometry of(
            final UUID routeId,
            final List<Jore4RouteInfrastructureLink> infrastructureLinks,
            final VehicleMode vehicleMode) {
        return ImmutableJore4RouteGeometry.builder()
                .routeId(routeId)
                .infrastructureLinks(infrastructureLinks)
                .vehicleMode(vehicleMode)
                .build();
    }
}
