package fi.hsl.jore.importer.feature.mapmatching.service;

import fi.hsl.jore.importer.feature.jore4.entity.VehicleMode;
import org.springframework.web.util.UriComponentsBuilder;

/** A factory class which allows us to get the full url of the map matching API. */
class MapMatchingApiUrlFactory {

    /** Prevents instantiation. */
    private MapMatchingApiUrlFactory() {}

    /**
     * Returns the url of the map matching API for the given vehicle mode. The vehicle mode selects the map matching
     * profile (e.g. {@code bus.json}, {@code tram.json} or {@code metro.json}).
     *
     * @param baseUrl The base url of the map matching API.
     * @param vehicleMode The vehicle mode of the route to be matched.
     * @throws IllegalArgumentException if the vehicle mode is {@link VehicleMode#UNKNOWN}.
     */
    static String buildMapMatchingApiUrl(final String baseUrl, final VehicleMode vehicleMode) {
        if (vehicleMode == VehicleMode.UNKNOWN) {
            throw new IllegalArgumentException("Cannot build map matching API url for an unknown vehicle mode");
        }
        return UriComponentsBuilder.fromUriString(baseUrl)
                .path("/api/match/public-transport-route/v1/{vehicleMode}.json")
                .buildAndExpand(vehicleMode.getValue())
                .toUriString();
    }
}
